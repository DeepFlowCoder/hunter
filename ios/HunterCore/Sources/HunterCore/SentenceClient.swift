import Foundation

public enum SentenceClient {
    /// Asks the Mac for today's sentence with the extensions credential. Never throws: every failure is an answer.
    public static func load(endpoint: Endpoint, credential: String, now: Date = Date(),
                            session: URLSession = SentenceClient.session) async -> SentenceFetch {
        var request = URLRequest(url: endpoint.sentence, timeoutInterval: 10)
        request.setValue("Bearer " + credential, forHTTPHeaderField: "Authorization")
        guard let (body, response) = try? await session.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode else { return .silent }
        return SentenceFetch.from(status: status, body: body, at: now)
    }

    public static let session = URLSession(configuration: .ephemeral)
}
