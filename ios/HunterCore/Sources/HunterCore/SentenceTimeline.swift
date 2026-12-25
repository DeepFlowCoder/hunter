import Foundation

/// The last sentence the widget showed, kept so a Mac that does not answer leaves it on screen with its time.
public struct CachedSentence: Codable, Equatable {
    public let frase: String
    public let madeAt: Date

    public init(frase: String, madeAt: Date) {
        self.frase = frase
        self.madeAt = madeAt
    }
}

/// What asking the Mac for today's sentence came to.
public enum SentenceFetch: Equatable {
    case answered(DailySentence, at: Date)
    /// No answer: timeout, Tailscale off, the Mac asleep, a gateway status, an answer that is not Hunter's, or
    /// something on the Mac's address that could not prove it is the Mac.
    case silent
    /// The Mac does not know this device: the app is no longer paired.
    case unpaired

    /// Reads the status and body of `GET /api/extensiones/frase`.
    public static func from(status: Int, body: Data, at now: Date) -> SentenceFetch {
        switch status {
        case 200:
            guard let sentence = try? JSONDecoder().decode(DailySentence.self, from: body) else { return .silent }
            return .answered(sentence, at: now)
        case 401:
            return .unpaired
        default:
            return .silent
        }
    }
}

/// What the widget draws.
public enum WidgetContent: Equatable {
    /// Today's sentence, as the Mac answered it now.
    case sentence(String, madeAt: Date)
    /// The Mac did not answer: the last sentence it gave, with the time the Mac made it.
    case lastKnown(String, madeAt: Date)
    /// The Mac answered and has no notice for today: before it went out, or a weekend.
    case noNotice(weekend: Bool)
    /// The Mac did not answer and the widget has no earlier sentence.
    case macSilent
    case unpaired
}

/// When the widget asks for its next entry, and what each answer of the Mac turns into. No polling: the system
/// reloads the timeline at the date given, and the app asks for a reload when it is used.
public enum SentenceTimeline {
    /// The weekday notice goes out after the 6:30 search; 7:00 leaves it time to be written.
    public static let refreshHour = 7

    /// The first weekday 7:00 strictly after `now`, in the calendar's own time zone.
    public static func nextRefresh(after now: Date, calendar: Calendar) -> Date {
        var cursor = now
        // Seven days always contain a weekday; the bound only keeps a broken calendar from looping.
        for _ in 0..<8 {
            guard let candidate = calendar.nextDate(
                after: cursor, matching: DateComponents(hour: refreshHour, minute: 0, second: 0),
                matchingPolicy: .nextTime) else { break }
            if !isWeekend(candidate, calendar: calendar) { return candidate }
            cursor = candidate
        }
        return now.addingTimeInterval(24 * 3600)
    }

    public static func isWeekend(_ date: Date, calendar: Calendar) -> Bool {
        let weekday = calendar.component(.weekday, from: date)
        return weekday == 1 || weekday == 7
    }

    /// The content to draw and the sentence to keep for next time (nil: nothing to keep).
    public static func resolve(
        fetch: SentenceFetch, cached: CachedSentence?, now: Date, calendar: Calendar
    ) -> (content: WidgetContent, cache: CachedSentence?) {
        switch fetch {
        case .answered(let sentence, let at):
            if let text = sentence.frase {
                let made = sentence.hecha ?? at
                return (.sentence(text, madeAt: made), CachedSentence(frase: text, madeAt: made))
            }
            return (.noNotice(weekend: isWeekend(now, calendar: calendar)), cached)
        case .silent:
            guard let cached else { return (.macSilent, nil) }
            return (.lastKnown(cached.frase, madeAt: cached.madeAt), cached)
        case .unpaired:
            return (.unpaired, nil)
        }
    }
}
