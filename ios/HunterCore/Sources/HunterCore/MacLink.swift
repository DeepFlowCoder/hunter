import Foundation

/// What the Mac proved when it answered a challenge: the server run to sign for, and how far its clock is from the
/// phone's. Requests are signed with the Mac's own time, so a phone whose clock is wrong still gets in.
public struct MacProof: Equatable {
    public let server: String
    /// The Mac's clock minus the phone's, in seconds.
    public let offset: TimeInterval
}

/// Why nothing signed was sent.
public enum MacRefusal: Equatable {
    /// Something answered on the Mac's address and could not prove it holds this device's key: another program,
    /// such as another account of the same Mac listening on Hunter's port while Hunter is off.
    case notYourMac
    /// The Mac does not know this device: unlinked, phone access off, or a pairing of an earlier version.
    case unpaired
    /// No answer: a timeout, Tailscale off, the Mac asleep, or a gateway status.
    case outage
}

public enum MacCheck: Equatable {
    case verified(MacProof)
    case refused(MacRefusal)
}

/// What a signed request came to.
public enum MacReply {
    /// The Mac proved itself, and this is its answer to the signed request.
    case answered(status: Int, data: Data)
    case refused(MacRefusal)
    /// The Mac proved itself, then the signed request got no answer.
    case lost(Error)
}

public typealias MacTransport = (URLRequest) async throws -> (Data, HTTPURLResponse)

/// The phone's side of tooling/phone_keys.py. Every exchange starts with a challenge carrying a fresh nonce, which
/// only the Mac that holds this device's key can answer; only then does a request go out, signed for that server
/// run with a nonce of its own. Whatever listens on the Mac's address therefore gets a device id and a nonce,
/// never a key, a cookie or a request it could send again.
public struct MacLink {
    public let endpoint: Endpoint
    public let key: DeviceKey
    public let purpose: Purpose
    private let transport: MacTransport
    private let now: () -> Date

    public init(endpoint: Endpoint, key: DeviceKey, purpose: Purpose,
                transport: @escaping MacTransport = MacLink.urlSession, now: @escaping () -> Date = Date.init) {
        self.endpoint = endpoint
        self.key = key
        self.purpose = purpose
        self.transport = transport
        self.now = now
    }

    /// `GET /api/reto`: asks the Mac to prove it holds this device's key.
    public func check() async -> MacCheck {
        guard let secret = Signing.data(base64url: key.key) else { return .refused(.unpaired) }
        return await check(secret)
    }

    private struct Challenge: Decodable {
        let servidor: String
        let hora: Int
        let firma: String
    }

    private func check(_ secret: Data) async -> MacCheck {
        let nonce = Signing.nonce()
        var request = URLRequest(url: endpoint.challenge(device: key.device, nonce: nonce, purpose: purpose),
                                 timeoutInterval: 10)
        request.httpMethod = "GET"
        let asked = now()
        let data: Data, response: HTTPURLResponse
        do {
            (data, response) = try await transport(request)
        } catch {
            return .refused(.outage)
        }
        if MacOutage.isOutage(status: response.statusCode) { return .refused(.outage) }
        // The Mac answers 401 for a device it does not know and 403 while phone access is off, which drops every
        // device. Something else on the address can say the same: that makes the app ask to pair again, and gets it
        // nothing.
        if [401, 403].contains(response.statusCode) { return .refused(.unpaired) }
        guard response.statusCode == 200, let answer = try? JSONDecoder().decode(Challenge.self, from: data),
              answer.servidor.range(of: "^[A-Za-z0-9_-]{1,64}$", options: .regularExpression) != nil,
              Signing.matches(key: secret, text: Signing.proofText(purpose: purpose, device: key.device, nonce: nonce,
                                                                   server: answer.servidor, time: answer.hora),
                              signature: answer.firma)
        else { return .refused(.notYourMac) }
        return .verified(MacProof(server: answer.servidor, offset: TimeInterval(answer.hora) - asked.timeIntervalSince1970))
    }

    /// Sends `request` signed with this device's key, after a challenge the Mac answered.
    public func send(_ request: URLRequest) async -> MacReply {
        await send(request, again: true)
    }

    private func send(_ request: URLRequest, again: Bool) async -> MacReply {
        guard let secret = Signing.data(base64url: key.key) else { return .refused(.unpaired) }
        let proof: MacProof
        switch await check(secret) {
        case .verified(let found): proof = found
        case .refused(let why): return .refused(why)
        }
        do {
            let (data, response) = try await transport(signed(request, secret: secret, proof: proof))
            // 403 is the Mac refusing the signature, so nothing ran: it restarted between the challenge and the
            // request, or the request took longer than its window. One new challenge and one more try.
            if response.statusCode == 403 && again { return await send(request, again: false) }
            return .answered(status: response.statusCode, data: data)
        } catch {
            return .lost(error)
        }
    }

    func signed(_ request: URLRequest, secret: Data, proof: MacProof) -> URLRequest {
        let time = Int((now().timeIntervalSince1970 + proof.offset).rounded())
        let nonce = Signing.nonce()
        let method = request.httpMethod ?? "GET"
        let target = request.url.map(Signing.target(of:)) ?? "/"
        let text = Signing.requestText(purpose: purpose, device: key.device, method: method, target: target,
                                       time: time, nonce: nonce, server: proof.server)
        var out = request
        out.setValue(Signing.header(device: key.device, time: time, nonce: nonce, server: proof.server,
                                    signature: Signing.sign(key: secret, text: text)),
                     forHTTPHeaderField: "Authorization")
        return out
    }

    /// No cookie store: a signed request carries only its signature.
    private static let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        return URLSession(configuration: configuration)
    }()

    public static let urlSession: MacTransport = { request in
        let (data, response) = try await MacLink.session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, http)
    }
}

/// The session the Mac opened for the app: its cookie's name and value. It lives only in the Mac's memory, so
/// stopping Hunter ends it, and it opens nothing without the Mac's own server behind it.
public struct MacSession: Decodable, Equatable {
    public let name: String
    public let value: String

    public init(name: String, value: String) {
        self.name = name
        self.value = value
    }

    private enum CodingKeys: String, CodingKey {
        case name = "cookie"
        case value = "sesion"
    }
}

public enum SessionOpening: Equatable {
    case opened(MacSession)
    case refused(MacRefusal)
}

extension MacLink {
    /// `POST /api/sesion`, signed with the app key: the session the web view and the deck send as their cookie. The
    /// Mac ends this device's earlier sessions when it opens one.
    public func openSession() async -> SessionOpening {
        var request = URLRequest(url: endpoint.session, timeoutInterval: 15)
        request.httpMethod = "POST"
        switch await send(request) {
        case .answered(200, let data):
            guard let session = try? JSONDecoder().decode(MacSession.self, from: data) else { return .refused(.outage) }
            return .opened(session)
        case .answered(401, _):
            return .refused(.unpaired)
        case .answered, .lost:
            return .refused(.outage)
        case .refused(let why):
            return .refused(why)
        }
    }
}
