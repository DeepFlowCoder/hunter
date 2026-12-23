import Foundation
import CryptoKit

/// The provider token APNs asks for: a JWT signed with ES256 by the person's own .p8 key (tooling/apns.py).
/// Pure on purpose: tests/test_apns_swift.py compiles this file alone on a Mac and checks the signature against the key.
enum ApnsFirma {
    static func clave(pem: String) -> P256.Signing.PrivateKey? {
        try? P256.Signing.PrivateKey(pemRepresentation: pem)
    }

    static func base64url(_ datos: Data) -> String {
        datos.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }

    /// `header.claims.signature`; the signature is the raw 64-byte r||s pair JWT uses, never DER.
    static func token(claveId: String, equipo: String, emitido: Date, clave: P256.Signing.PrivateKey) -> String? {
        let cabecera: [String: Any] = ["alg": "ES256", "kid": claveId]
        let cuerpo: [String: Any] = ["iss": equipo, "iat": Int(emitido.timeIntervalSince1970)]
        guard let h = try? JSONSerialization.data(withJSONObject: cabecera, options: [.sortedKeys]),
              let c = try? JSONSerialization.data(withJSONObject: cuerpo, options: [.sortedKeys]),
              let firma = try? clave.signature(for: Data((base64url(h) + "." + base64url(c)).utf8)) else { return nil }
        return base64url(h) + "." + base64url(c) + "." + base64url(firma.rawRepresentation)
    }
}
