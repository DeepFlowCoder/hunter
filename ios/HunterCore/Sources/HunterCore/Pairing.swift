import Foundation

/// What the person gives the app to pair: the QR of Ajustes → Teléfono, or the Mac's name and its 8-digit code.
public enum PairingInput: Equatable {
    case qr(host: String, token: String)
    case code(host: String, digits: String)
}

public enum PairingError: Error, Equatable {
    case notHunterCode
    case invalidHost
    case invalidCode
}

public enum Pairing {
    /// The QR holds `https://<mac>.<tailnet>.ts.net/emparejar?t=<token>`. Anything else is not Hunter's.
    public static func parseQR(_ payload: String) throws -> PairingInput {
        guard let parts = URLComponents(string: payload.trimmingCharacters(in: .whitespacesAndNewlines)),
              parts.scheme?.lowercased() == "https", parts.path == "/emparejar",
              parts.user == nil, parts.password == nil, parts.port == nil,
              let host = parts.host,
              let token = parts.queryItems?.first(where: { $0.name == "t" })?.value,
              token.range(of: "^[A-Za-z0-9_-]{16,128}$", options: .regularExpression) != nil
        else { throw PairingError.notHunterCode }
        return .qr(host: try validHost(host), token: token)
    }

    /// The typed code: spaces and dashes are ignored, exactly 8 digits remain.
    public static func code(host: String, typed: String) throws -> PairingInput {
        let digits = typed.filter { $0.isASCII && $0.isNumber }
        guard digits.count == 8, typed.allSatisfy({ $0.isNumber || $0 == " " || $0 == "-" }) else { throw PairingError.invalidCode }
        return .code(host: try validHost(host), digits: digits)
    }

    /// The Mac's full tailnet name, as phone.valid_host accepts it: a bare dotted hostname, and for `ts.net` the
    /// machine name in front of the tailnet's (the network's name alone answers nothing).
    public static func validHost(_ text: String) throws -> String {
        let host = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            .trimmingCharacters(in: CharacterSet(charactersIn: "."))
        let label = "[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
        guard host.count <= 253, host.range(of: "^\(label)(\\.\(label))+$", options: .regularExpression) != nil else {
            throw PairingError.invalidHost
        }
        let labels = host.split(separator: ".")
        if labels.suffix(2) == ["ts", "net"] && labels.count < 4 { throw PairingError.invalidHost }
        return host
    }

    /// `tailscale serve` answers on the Mac's `*.ts.net` name, which only the person's own tailnet resolves. Any other
    /// name is asked about before the code goes to it: whoever answers there would get the pairing.
    public static func needsConfirmation(_ input: PairingInput) -> Bool {
        switch input {
        case .qr(let host, _), .code(let host, _): return !host.hasSuffix(".ts.net")
        }
    }
}

/// The body of `POST /api/emparejar`.
public struct PairingRequest: Encodable, Equatable {
    public let t: String?
    public let codigo: String?

    public init(_ input: PairingInput) {
        switch input {
        case .qr(_, let token): t = token; codigo = nil
        case .code(_, let digits): t = nil; codigo = digits
        }
    }

    public func body() throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        return try encoder.encode(self)
    }
}

/// The Mac's answer: the device's id and its two keys, base64url. They leave the Mac once, here, and never travel
/// again: the app signs with them.
public struct PairingResponse: Decodable, Equatable {
    public let dispositivo: String
    public let llaveApp: String
    public let llaveExtensiones: String

    public init(dispositivo: String, llaveApp: String, llaveExtensiones: String) {
        self.dispositivo = dispositivo
        self.llaveApp = llaveApp
        self.llaveExtensiones = llaveExtensiones
    }

    private enum CodingKeys: String, CodingKey {
        case dispositivo
        case llaveApp = "llave_app"
        case llaveExtensiones = "llave_extensiones"
    }

    public var appKey: DeviceKey { DeviceKey(device: dispositivo, key: llaveApp) }
    public var extensionsKey: DeviceKey { DeviceKey(device: dispositivo, key: llaveExtensiones) }
}

public struct ServerError: Decodable, Equatable {
    public let error: String
}
