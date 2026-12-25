import Foundation
import CryptoKit

/// Which of a pairing's two keys signs. `app` opens a session and stays behind Face ID; `extensions` opens only the
/// Mac's extension routes, so the widget, the notice and the share sheet can read it without Face ID.
public enum Purpose: String, Codable {
    case app
    case extensions = "extensiones"
}

/// One of the device's keys as the Mac minted it when pairing: the device's id on the Mac and the key, base64url.
public struct DeviceKey: Codable, Equatable {
    public let device: String
    public let key: String

    public init(device: String, key: String) {
        self.device = device
        self.key = key
    }
}

/// The two texts the Mac and the phone sign with a device key, byte for byte as tooling/phone_keys.py builds them
/// (`proof_text`, `request_text`); Fixtures/signing.json pins both sides to the same vectors. A proof's text starts
/// apart from a request's, so the Mac's answer to a challenge can never pass as a signed request.
public enum Signing {
    public static func proofText(purpose: Purpose, device: String, nonce: String, server: String, time: Int) -> String {
        "hunter-mac-v1\n\(purpose.rawValue)\n\(device)\n\(nonce)\n\(server)\n\(time)"
    }

    public static func requestText(purpose: Purpose, device: String, method: String, target: String, time: Int,
                                   nonce: String, server: String) -> String {
        "hunter-request-v1\n\(purpose.rawValue)\n\(device)\n\(method)\n\(target)\n\(time)\n\(nonce)\n\(server)"
    }

    /// HMAC-SHA256 of `text`, base64url without padding.
    public static func sign(key: Data, text: String) -> String {
        let mac = HMAC<SHA256>.authenticationCode(for: Data(text.utf8), using: SymmetricKey(data: key))
        return base64url(Data(mac))
    }

    /// Whether `signature` is `key`'s HMAC of `text`, compared in constant time.
    public static func matches(key: Data, text: String, signature: String) -> Bool {
        guard let given = data(base64url: signature), given.count == SHA256.byteCount else { return false }
        return HMAC<SHA256>.isValidAuthenticationCode(given, authenticating: Data(text.utf8), using: SymmetricKey(data: key))
    }

    /// The `Authorization` value the Mac parses (phone_keys.parse_header).
    public static func header(device: String, time: Int, nonce: String, server: String, signature: String) -> String {
        "Hunter dispositivo=\(device), hora=\(time), nonce=\(nonce), servidor=\(server), firma=\(signature)"
    }

    /// 144 random bits from the system's secure generator: 24 base64url characters, inside the Mac's 16 to 64.
    public static func nonce() -> String {
        SymmetricKey(size: SymmetricKeySize(bitCount: 144)).withUnsafeBytes { base64url(Data($0)) }
    }

    public static func base64url(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    public static func data(base64url text: String) -> Data? {
        guard text.range(of: "^[A-Za-z0-9_-]*$", options: .regularExpression) != nil else { return nil }
        var plain = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        plain += String(repeating: "=", count: (4 - plain.count % 4) % 4)
        return Data(base64Encoded: plain)
    }

    /// The request target as it goes on the request line, which is what the Mac signs against (`h.path`): the
    /// percent-encoded path and query, never the host.
    public static func target(of url: URL) -> String {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: true) else { return "/" }
        let path = parts.percentEncodedPath.isEmpty ? "/" : parts.percentEncodedPath
        return parts.percentEncodedQuery.map { path + "?" + $0 } ?? path
    }
}
