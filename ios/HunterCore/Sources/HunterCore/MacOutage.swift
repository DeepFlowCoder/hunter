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

    /// A main-frame load that failed before showing a page. Only a load the app itself cancelled (a link sent to
    /// Safari, a download taking over) leaves the page as it is; any other failure would leave a blank page or hide the
    /// one shown, so it shows the same screen as an outage, which says what to check.
    public static func failsTheLoad(_ error: Error) -> Bool {
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain && ns.code == NSURLErrorCancelled { return false }
        if ns.domain == "WebKitErrorDomain" && [101, 102].contains(ns.code) { return false }
        return true
    }

    public static func isOutage(_ error: Error) -> Bool {
        let ns = error as NSError
        return ns.domain == NSURLErrorDomain && unreachableCodes.contains(ns.code)
    }
}
