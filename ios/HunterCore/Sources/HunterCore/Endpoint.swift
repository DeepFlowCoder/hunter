import Foundation

/// The paired Mac's address. https on the tailnet host `tailscale serve` answers on; `secure: false` exists only so
/// the app's test build can reach the CI server, which has no certificate.
public struct Endpoint: Equatable {
    public let host: String
    public let secure: Bool
    public let port: Int?

    /// `port` exists for the test build too: it aims the app at a port where nothing listens.
    public init(host: String, secure: Bool = true, port: Int? = nil) {
        self.host = host
        self.secure = secure
        self.port = port
    }

    public var home: URL { url("/") }
    public var pairing: URL { url("/api/emparejar") }
    public var sentence: URL { url("/api/extensiones/frase") }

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
