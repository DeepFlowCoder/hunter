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

    public var home: URL { url("/") }
    public var pairing: URL { url("/api/emparejar") }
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

    func url(_ path: String) -> URL {
        var parts = URLComponents()
        parts.scheme = secure ? "https" : "http"
        parts.host = host
        parts.port = port
        parts.path = path
        return parts.url!
    }

    /// The device cookie, ready for the web view's non-persistent store: Secure, so it goes only over https.
    public func deviceCookie(name: String, value: String, seconds: Int, now: Date = Date()) -> HTTPCookie? {
        var props: [HTTPCookiePropertyKey: Any] = [
            .name: name, .value: value, .domain: host, .path: "/",
            .expires: now.addingTimeInterval(TimeInterval(seconds)),
            HTTPCookiePropertyKey("HttpOnly"): "TRUE",
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteStrict,
        ]
        if secure { props[.secure] = "TRUE" }
        return HTTPCookie(properties: props)
    }
}
