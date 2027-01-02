import Foundation

/// What a share sheet handed over: the page's address, when there is one, and any text that came with it.
public struct SharedItem: Equatable {
    public let url: String?
    public let text: String?

    public init(url: String?, text: String?) {
        self.url = url
        self.text = text
    }

    /// The first web address among `urls` (a share can carry a file or an app link first) and every text, in order.
    public static func choose(urls: [URL], texts: [String]) -> SharedItem {
        let web = urls.first { ["http", "https"].contains($0.scheme?.lowercased() ?? "") }
        let text = texts.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        return SharedItem(url: web?.absoluteString, text: text.isEmpty ? nil : text.joined(separator: "\n"))
    }

    public var isEmpty: Bool { url == nil && text == nil }
}

public enum ShareRequest {
    /// `POST /api/extensiones/compartir` with `{url, text}` as JSON, to be signed with the extensions key (MacLink).
    /// `role` carries the Puesto and Empresa the person confirmed after the Mac asked for them.
    public static func make(endpoint: Endpoint, item: SharedItem, role: RoleAsk? = nil) throws -> URLRequest {
        var request = URLRequest(url: endpoint.share, timeoutInterval: 60)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: String] = [:]
        if let url = item.url { body["url"] = url }
        if let text = item.text { body["text"] = text }
        if let role { body["puesto"] = role.puesto; body["empresa"] = role.empresa }
        request.httpBody = try JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        return request
    }

    /// Sends `item` once the Mac proved it holds the extensions key, and turns every answer into the sheet's sentence.
    public static func send(_ item: SharedItem, role: RoleAsk? = nil, endpoint: Endpoint, key: DeviceKey,
                            transport: @escaping MacTransport = MacLink.urlSession) async -> ShareOutcome {
        guard let request = try? make(endpoint: endpoint, item: item, role: role) else { return .failed }
        switch await MacLink(endpoint: endpoint, key: key, purpose: .extensions, transport: transport).send(request) {
        case .answered(let status, let data): return ShareOutcome.interpret(status: status, data: data)
        case .refused(let why): return ShareOutcome.interpret(why)
        case .lost(let error): return ShareOutcome.interpret(error)
        }
    }
}

/// The two fields the sheet shows when a LinkedIn job names no role yet: what the Mac guessed from the shared
/// sentence, for the person to correct and confirm with «Guardar».
public struct RoleAsk: Equatable, Decodable {
    public var puesto: String
    public var empresa: String

    public init(puesto: String, empresa: String) {
        self.puesto = puesto
        self.empresa = empresa
    }

    public var isComplete: Bool {
        !puesto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !empresa.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
}

/// The sentence the sheet shows, and whether the role is now in Hunter.
public struct ShareOutcome: Equatable {
    public let saved: Bool
    public let sentence: String
    /// Set when the Mac needs Puesto and Empresa before it saves anything.
    public let ask: RoleAsk?

    public init(saved: Bool, sentence: String, ask: RoleAsk? = nil) {
        self.saved = saved
        self.sentence = sentence
        self.ask = ask
    }

    public static let nothingToSend = ShareOutcome(saved: false, sentence: "No hay nada que mandar: comparte una dirección web.")
    public static let notPaired = ShareOutcome(saved: false, sentence: "Hunter no está emparejado con tu Mac. Abre la app de Hunter y empareja.")
    public static let unpaired = ShareOutcome(saved: false, sentence: "Esta app ya no está emparejada con tu Mac. Abre Hunter y empareja de nuevo.")
    public static let outage = ShareOutcome(saved: false, sentence: "Tu Mac no contesta. Revisa que esté encendida, con Hunter abierto y Tailscale activo.")
    /// A page can take the Mac longer than the request waits (page reads, redirects, a model's extraction), and the
    /// role may still land; a dead Mac looks the same from here, so the sentence keeps the outage checks.
    public static let slow = ShareOutcome(saved: false, sentence: "Tu Mac tarda en contestar. Puede que aún esté leyendo la página: mira en Decidir en un momento. Si no aparece, revisa que esté encendida, con Hunter abierto y Tailscale activo.")
    public static let failed = ShareOutcome(saved: false, sentence: "No pude mandarlo a Hunter. Inténtalo de nuevo.")
    public static let notYourMac = ShareOutcome(saved: false, sentence: "Lo que contestó en la dirección de tu Mac no pudo probar que es tu Hunter, así que no le mandé nada. Abre Hunter en tu Mac e inténtalo de nuevo.")

    private struct Answer: Decodable {
        let ok: Bool
        let mensaje: String
        let pide: RoleAsk?
    }

    /// The Mac's own sentence when it gave one (200 saved, 422 and similar refused), else a fixed one by status.
    public static func interpret(status: Int, data: Data) -> ShareOutcome {
        if MacOutage.isOutage(status: status) { return .outage }
        if status == 401 { return .unpaired }
        if let answer = try? JSONDecoder().decode(Answer.self, from: data), !answer.mensaje.isEmpty {
            return ShareOutcome(saved: status == 200 && answer.ok, sentence: answer.mensaje, ask: status == 200 ? nil : answer.pide)
        }
        return .failed
    }

    public static func interpret(_ refusal: MacRefusal) -> ShareOutcome {
        switch refusal {
        case .notYourMac: return .notYourMac
        case .unpaired: return .unpaired
        case .outage: return .outage
        }
    }

    public static func interpret(_ error: Error) -> ShareOutcome {
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorTimedOut { return .slow }
        return MacOutage.isOutage(error) ? .outage : .failed
    }
}
