import Foundation

public enum SentenceClient {
    /// Asks the Mac for today's sentence, signed with the extensions key once the Mac proved it holds it. Never
    /// throws: every failure is an answer, and only the Mac saying it does not know this device is an unpairing.
    public static func load(endpoint: Endpoint, key: DeviceKey, now: Date = Date(),
                            transport: @escaping MacTransport = MacLink.urlSession) async -> SentenceFetch {
        let link = MacLink(endpoint: endpoint, key: key, purpose: .extensions, transport: transport)
        switch await link.send(Notice.sentenceRequest(endpoint: endpoint)) {
        case .answered(let status, let body): return SentenceFetch.from(status: status, body: body, at: now)
        case .refused(.unpaired): return .unpaired
        case .refused, .lost: return .silent
        }
    }
}
