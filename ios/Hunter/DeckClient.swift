import Foundation
import HunterCore

enum DeckClientError: Error {
    case outage      // the Mac does not answer
    case unpaired    // the Mac no longer knows this phone
    case stale       // the session's token expired, or the session was renewed: nothing was decided
    case closed      // no new session: the app already shows why (outage, not your Mac, pair again)
    case bad         // an answer the app cannot read
}

/// Hunter's two doors for the deck: the JSON of Por decidir and `/disposicion`. The requests carry the session the Mac
/// opened for this phone as the Mac's own cookie, by hand: a session cookie is Secure, which URLSession will not send
/// to the CI server's http address, and the decisions must carry the token of the session that dealt the cards.
@MainActor
final class DeckClient {
    private let endpoint: Endpoint
    private var current: MacSession
    private let renew: (MacSession) async -> MacSession?
    private let session: URLSession

    init(endpoint: Endpoint, session: MacSession, renew: @escaping (MacSession) async -> MacSession?) {
        self.endpoint = endpoint
        current = session
        self.renew = renew
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        self.session = URLSession(configuration: configuration)
    }

    func fetch(key: String? = nil) async throws -> DeckPage {
        let (data, status) = try await perform(URLRequest(url: endpoint.deck(key: key), timeoutInterval: endpoint.timeout(15)))
        if status == 401 || status == 403 { throw DeckClientError.unpaired }
        guard status == 200, let page = try? DeckPage.decode(data) else { throw DeckClientError.bad }
        return page
    }

    func send(_ batch: [DeckDecision], csrf: String) async throws -> [DeckResult] {
        var request = URLRequest(url: endpoint.decisions, timeoutInterval: endpoint.timeout(20))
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

    /// One request with the session's cookie. When the Mac answers that it has no session (Hunter restarted, or a newer
    /// session replaced this one) the app opens a new one: a read is asked again, a decision goes back to the deck,
    /// which reads a new token first, since the Mac decided nothing without a session.
    private func perform(_ request: URLRequest, again: Bool = true) async throws -> (Data, Int) {
        var sent = request
        sent.httpShouldHandleCookies = false
        sent.setValue("\(current.name)=\(current.value)", forHTTPHeaderField: "Cookie")
        let data: Data, http: HTTPURLResponse?
        do {
            let (body, response) = try await session.data(for: sent)
            data = body
            http = response as? HTTPURLResponse
        } catch let error where MacOutage.isOutage(error) {
            throw DeckClientError.outage
        }
        let status = http?.statusCode ?? 0
        if MacOutage.isOutage(status: status) { throw DeckClientError.outage }
        if http?.value(forHTTPHeaderField: "X-Hunter-Session") == "none" {
            guard again, let fresh = await renew(current) else { throw DeckClientError.closed }
            current = fresh
            if request.httpMethod == "POST" { throw DeckClientError.stale }
            return try await perform(request, again: false)
        }
        return (data, status)
    }
}
