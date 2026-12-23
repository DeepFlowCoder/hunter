import Foundation
import HunterCore

enum DeckClientError: Error {
    case outage      // the Mac does not answer
    case unpaired    // the Mac no longer knows this phone
    case stale       // the session's token expired: nothing was decided
    case bad         // an answer the app cannot read
}

/// Hunter's two doors for the deck: the JSON of Por decidir and `/disposicion`. The requests carry the device
/// credential as the Mac's own cookie, and the session the Mac opens for it, by hand: a session cookie is Secure,
/// which URLSession will not send to the CI server's http address, and the decisions must carry the token of the
/// session that dealt the cards.
@MainActor
final class DeckClient {
    private let endpoint: Endpoint
    private let secret: DeviceSecret
    private let session: URLSession
    private var cookies: [String: String] = [:]

    init(endpoint: Endpoint, secret: DeviceSecret) {
        self.endpoint = endpoint
        self.secret = secret
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        session = URLSession(configuration: configuration)
    }

    func fetch(key: String? = nil) async throws -> DeckPage {
        let (data, status) = try await perform(URLRequest(url: endpoint.deck(key: key), timeoutInterval: 15))
        if status == 401 || status == 403 { throw DeckClientError.unpaired }
        guard status == 200, let page = try? DeckPage.decode(data) else { throw DeckClientError.bad }
        return page
    }

    func send(_ batch: [DeckDecision], csrf: String) async throws -> [DeckResult] {
        var request = URLRequest(url: endpoint.decisions, timeoutInterval: 20)
        request.httpMethod = "POST"
        request.httpBody = try DeckWire.body(csrf: csrf, batch: batch)
        request.setValue("application/x-www-form-urlencoded; charset=UTF-8", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let (data, status) = try await perform(request)
        if status == 403 { throw DeckClientError.stale }
        guard status == 200, let answer = try? DeckAnswer.decode(data), answer.results.count == batch.count else {
            throw DeckClientError.bad
        }
        return answer.results
    }

    private func perform(_ request: URLRequest) async throws -> (Data, Int) {
        var request = request
        request.httpShouldHandleCookies = false
        request.setValue(cookieHeader(), forHTTPHeaderField: "Cookie")
        do {
            let (data, response) = try await session.data(for: request)
            let http = response as? HTTPURLResponse
            remember(http, url: request.url)
            let status = http?.statusCode ?? 0
            if MacOutage.isOutage(status: status) { throw DeckClientError.outage }
            return (data, status)
        } catch let error as DeckClientError {
            throw error
        } catch let error where MacOutage.isOutage(error) {
            throw DeckClientError.outage
        }
    }

    private func cookieHeader() -> String {
        var all = cookies
        all[secret.cookieName] = secret.credential
        return all.map { "\($0.key)=\($0.value)" }.joined(separator: "; ")
    }

    private func remember(_ response: HTTPURLResponse?, url: URL?) {
        guard let response, let url else { return }
        var fields: [String: String] = [:]
        for (key, value) in response.allHeaderFields {
            if let key = key as? String, let value = value as? String { fields[key] = value }
        }
        for cookie in HTTPCookie.cookies(withResponseHeaderFields: fields, for: url) where cookie.name != secret.cookieName {
            cookies[cookie.name] = cookie.value
        }
    }
}
