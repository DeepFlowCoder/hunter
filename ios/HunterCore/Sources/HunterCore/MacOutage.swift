import Foundation

/// When the Mac does not answer: a timeout, Tailscale off or the Mac asleep (no connection), or the gateway
/// statuses `tailscale serve` gives while Hunter's server is down.
public enum MacOutage {
    public static let gatewayStatuses: Set<Int> = [502, 503, 504]

    public static func isOutage(status: Int) -> Bool { gatewayStatuses.contains(status) }

    /// NSURLError codes of an address nobody answers.
    static let unreachableCodes: Set<Int> = [
        NSURLErrorTimedOut, NSURLErrorCannotFindHost, NSURLErrorCannotConnectToHost,
        NSURLErrorNetworkConnectionLost, NSURLErrorDNSLookupFailed, NSURLErrorNotConnectedToInternet,
    ]

    public static func isOutage(_ error: Error) -> Bool {
        let ns = error as NSError
        return ns.domain == NSURLErrorDomain && unreachableCodes.contains(ns.code)
    }
}
