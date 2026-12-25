import XCTest
@testable import HunterCore

/// The widget asks for its next entry after 7:00 on weekdays and keeps the last sentence when the Mac is silent
/// (the task's brief for the widget of the iPhone app). Dates are in America/Monterrey, the maker's zone.
final class SentenceTimelineTests: XCTestCase {
    private var calendar: Calendar = {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "America/Monterrey")!
        return c
    }()

    private func at(_ iso: String) -> Date {
        let f = ISO8601DateFormatter()
        f.timeZone = calendar.timeZone
        f.formatOptions = [.withInternetDateTime]
        return f.date(from: iso)!
    }

    // 2026-12-21 is a Monday, 2026-12-25 a Friday.
    func testBeforeSevenOnAWeekdayTheNextEntryIsThatMorning() {
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-22T06:10:00-06:00"), calendar: calendar),
                       at("2026-12-22T07:00:00-06:00"))
    }

    func testAfterSevenOnAWeekdayTheNextEntryIsTomorrowMorning() {
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-22T07:00:00-06:00"), calendar: calendar),
                       at("2026-12-23T07:00:00-06:00"))
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-22T15:44:00-06:00"), calendar: calendar),
                       at("2026-12-23T07:00:00-06:00"))
    }

    func testFridayAfternoonAndTheWeekendWaitForMonday() {
        let monday = at("2026-12-28T07:00:00-06:00")
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-25T18:00:00-06:00"), calendar: calendar), monday)
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-26T09:00:00-06:00"), calendar: calendar), monday)
        XCTAssertEqual(SentenceTimeline.nextRefresh(after: at("2026-12-27T06:00:00-06:00"), calendar: calendar), monday)
    }

    func testTheMacsSentenceIsShownWithTheTimeItMadeAndKept() {
        let made = at("2026-12-22T06:41:00-06:00")
        let answer = SentenceFetch.from(
            status: 200,
            body: Data(#"{"frase":"Va bien · 2 decisiones · Entrevista: Kiln","hecha":"2026-12-22T06:41:00-06:00"}"#.utf8),
            at: at("2026-12-22T07:00:00-06:00"))
        let out = SentenceTimeline.resolve(fetch: answer, cached: nil, now: at("2026-12-22T07:00:00-06:00"), calendar: calendar)
        XCTAssertEqual(out.content, .sentence("Va bien · 2 decisiones · Entrevista: Kiln", madeAt: made))
        XCTAssertEqual(out.cache, CachedSentence(frase: "Va bien · 2 decisiones · Entrevista: Kiln", madeAt: made))
    }

    func testAnOldNoticeWithoutATimeUsesTheTimeOfTheAnswer() {
        let now = at("2026-12-22T07:00:00-06:00")
        let answer = SentenceFetch.from(status: 200, body: Data(#"{"frase":"Va bien","hecha":null}"#.utf8), at: now)
        XCTAssertEqual(SentenceTimeline.resolve(fetch: answer, cached: nil, now: now, calendar: calendar).content,
                       .sentence("Va bien", madeAt: now))
    }

    func testASilentMacKeepsTheLastSentenceWithItsTime() {
        let kept = CachedSentence(frase: "Va bien · 1 decisión", madeAt: at("2026-12-22T06:41:00-06:00"))
        let out = SentenceTimeline.resolve(fetch: .silent, cached: kept, now: at("2026-12-23T07:00:00-06:00"), calendar: calendar)
        XCTAssertEqual(out.content, .lastKnown("Va bien · 1 decisión", madeAt: kept.madeAt))
        XCTAssertEqual(out.cache, kept)
    }

    func testASilentMacWithNothingKeptSaysSo() {
        let out = SentenceTimeline.resolve(fetch: .silent, cached: nil, now: at("2026-12-22T07:00:00-06:00"), calendar: calendar)
        XCTAssertEqual(out.content, .macSilent)
    }

    func testNoNoticeIsNotAnOutageAndKeepsWhatWasKept() {
        let kept = CachedSentence(frase: "Va bien", madeAt: at("2026-12-21T06:41:00-06:00"))
        let nulls = SentenceFetch.from(status: 200, body: Data(#"{"frase":null,"hecha":null}"#.utf8), at: Date())
        XCTAssertEqual(SentenceTimeline.resolve(fetch: nulls, cached: kept, now: at("2026-12-26T09:00:00-06:00"), calendar: calendar).content,
                       .noNotice(weekend: true))
        let weekday = SentenceTimeline.resolve(fetch: nulls, cached: kept, now: at("2026-12-22T07:00:00-06:00"), calendar: calendar)
        XCTAssertEqual(weekday.content, .noNotice(weekend: false))
        XCTAssertEqual(weekday.cache, kept)
    }

    func testStatusesAreClassifiedAndAnUnpairedPhoneDropsTheKeptSentence() {
        let now = Date()
        XCTAssertEqual(SentenceFetch.from(status: 401, body: Data(), at: now), .unpaired)
        // 403 is the Mac refusing a signature twice (MacLink tries again once): no unpairing.
        for status in [502, 503, 504, 500, 404, 403] {
            XCTAssertEqual(SentenceFetch.from(status: status, body: Data(), at: now), .silent, "status \(status)")
        }
        XCTAssertEqual(SentenceFetch.from(status: 200, body: Data("<html>".utf8), at: now), .silent)
        let kept = CachedSentence(frase: "Va bien", madeAt: now)
        let out = SentenceTimeline.resolve(fetch: .unpaired, cached: kept, now: now, calendar: calendar)
        XCTAssertEqual(out.content, .unpaired)
        XCTAssertNil(out.cache)
    }

    func testOnlyCountsShowOnALockedPhone() {
        let parts = SentenceParts.split("Va bien · 2 decisiones · 1 respondió · invitación de Kiln · Entrevista: Kiln, Atlas · Atlas: entrevista el jue 3 dic, 10:00")
        XCTAssertEqual(parts.map(\.sensitive), [false, false, false, true, true, true])
        XCTAssertEqual(SentenceParts.split("3 se atoraron · 1 decisión").map(\.sensitive), [false, false])
    }

    func testAPieceTheAppDoesNotKnowStaysHiddenWhileLocked() {
        XCTAssertEqual(SentenceParts.split("Va bien · Algo nuevo de Kiln").map(\.sensitive), [false, true])
    }
}
