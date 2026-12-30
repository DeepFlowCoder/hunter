import Foundation

/// The paired Mac's address. https on the tailnet host `tailscale serve` answers on; `secure: false` exists only so
/// the app's test build can reach the CI server, which has no certificate.
public struct Endpoint: Equatable {
    public let host: String
    public let secure: Bool
    public let port: Int?

    /// `port` is set only by the app's test build, to aim it at a port where nothing listens.
    public init(host: String, secure: Bool = true, port: Int? = nil) {
        self.host = host
        self.secure = secure
        self.port = port
    }

    /// Seconds a page or the deck may take before the app shows «Tu Mac no contesta»: `seconds` from the Mac. The test
    /// build's http server shares its CI runner with the simulator and has taken over 15 s to answer the deck there,
    /// and on iOS 27 WebKit moves each first http page into a new web process before showing it, so the test build
    /// waits four times as long.
    public func timeout(_ seconds: TimeInterval) -> TimeInterval { secure ? seconds : seconds * 4 }

    public var home: URL { url("/") }
    public var pairing: URL { url("/api/emparejar") }
    public var session: URL { url("/api/sesion") }
    public var sentence: URL { url("/api/extensiones/frase") }
    public var decisions: URL { url("/disposicion") }

    /// Por decidir as JSON; `key` asks for that one role's card as the lane deals it now.
    public func deck(key: String? = nil) -> URL {
        guard let key else { return url("/telefono/decidir.json") }
        var parts = URLComponents(url: url("/telefono/decidir.json"), resolvingAgainstBaseURL: false)!
        // `+` and `&` in a key would otherwise be read by the Mac as a space and a new field.
        parts.percentEncodedQuery = "k=" + (key.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")
        return parts.url!
    }

    /// A page of the Mac by its path and query, as the web tabs open it.
    public func page(_ path: String) -> URL? {
        URL(string: path, relativeTo: home)?.absoluteURL
    }
    public var share: URL { url("/api/extensiones/compartir") }
    public var noticesOn: URL { url("/api/extensiones/aviso/activar") }
    public var noticesOff: URL { url("/api/extensiones/aviso/desactivar") }
    public var noticesTest: URL { url("/api/extensiones/aviso/probar") }

    /// The challenge the Mac answers with its proof (phone_keys.proof). Every value is base64url or a fixed word.
    public func challenge(device: String, nonce: String, purpose: Purpose) -> URL {
        var parts = URLComponents(url: url("/api/reto"), resolvingAgainstBaseURL: false)!
        parts.percentEncodedQuery = [("dispositivo", device), ("nonce", nonce), ("uso", purpose.rawValue)]
            .map { "\($0)=\($1.addingPercentEncoding(withAllowedCharacters: Self.unreserved) ?? "")" }
            .joined(separator: "&")
        return parts.url!
    }

    private static let unreserved = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")

    func url(_ path: String) -> URL {
        var parts = URLComponents()
        parts.scheme = secure ? "https" : "http"
        parts.host = host
        parts.port = port
        parts.path = path
        return parts.url!
    }

    /// The Mac's session cookie for the web view's non-persistent store: no expiry, so it ends with the store; Secure,
    /// so it goes only over https; HttpOnly, so the pages' own scripts never read it.
    public func sessionCookie(_ session: MacSession) -> HTTPCookie? {
        var props: [HTTPCookiePropertyKey: Any] = [
            .name: session.name, .value: session.value, .domain: host, .path: "/",
            HTTPCookiePropertyKey("HttpOnly"): "TRUE",
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteStrict,
        ]
        if secure { props[.secure] = "TRUE" }
        return HTTPCookie(properties: props)
    }
}
