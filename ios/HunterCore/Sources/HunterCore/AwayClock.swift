import Foundation

/// What the app does when it becomes active again: Face ID after five minutes away, a reload before that, and
/// nothing when it never went to the background (Control Center, a call, the Face ID sheet closing).
public enum AwayClock {
    public enum Return: Equatable {
        case nothing
        case reload
        case unlock
    }

    public static let limit: TimeInterval = 5 * 60

    /// `leftAt` is when the app went to the background, nil when it has not since the last return.
    /// A clock that moved back counts as away: the gap cannot be trusted.
    public static func onReturn(leftAt: Date?, now: Date) -> Return {
        guard let leftAt else { return .nothing }
        let gap = now.timeIntervalSince(leftAt)
        return gap < 0 || gap >= limit ? .unlock : .reload
    }
}
