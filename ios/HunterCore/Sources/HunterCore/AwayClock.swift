import Foundation

/// When Face ID is asked again: on a cold open, and after five minutes away from the app.
public enum AwayClock {
    public static let limit: TimeInterval = 5 * 60

    /// `leftAt` is when the app went to the background; nil means it has not been in the foreground yet this run.
    /// A clock that moved back counts as away: the gap cannot be trusted.
    public static func needsUnlock(leftAt: Date?, now: Date) -> Bool {
        guard let leftAt else { return true }
        let gap = now.timeIntervalSince(leftAt)
        return gap < 0 || gap >= limit
    }
}
