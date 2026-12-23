import HunterCore
import SwiftUI
import WidgetKit

/// Today's sentence of the weekday notice, asked of the Mac with the extensions credential. The timeline has one
/// entry and asks for the next at 7:00 of the next weekday; the app asks for a reload whenever it is used.
struct SentenceProvider: TimelineProvider {
    func placeholder(in context: Context) -> SentenceEntry { sample }

    func getSnapshot(in context: Context, completion: @escaping (SentenceEntry) -> Void) {
        if context.isPreview { return completion(sample) }
        Task { completion(await load()) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<SentenceEntry>) -> Void) {
        Task {
            let entry = await load()
            let next = SentenceTimeline.nextRefresh(after: entry.date, calendar: .current)
            completion(Timeline(entries: [entry], policy: .after(next)))
        }
    }

    private var sample: SentenceEntry {
        SentenceEntry(date: Date(), content: .sentence("Va bien · 2 decisiones · 1 respondió", madeAt: Date()))
    }

    private func load() async -> SentenceEntry {
        let now = Date()
        guard let host = SharedStore.host else {
            SharedStore.sentence = nil
            return SentenceEntry(date: now, content: .unpaired)
        }
        // A credential that cannot be read (the phone has not been unlocked since it started) is not an unpairing.
        let fetch: SentenceFetch
        if let credential = SharedStore.loadExtensionsCredential() {
            fetch = await SentenceClient.load(endpoint: Endpoint(host: host), credential: credential, now: now)
        } else {
            fetch = .silent
        }
        let result = SentenceTimeline.resolve(fetch: fetch, cached: SharedStore.sentence, now: now, calendar: .current)
        SharedStore.sentence = result.cache
        return SentenceEntry(date: now, content: result.content)
    }
}

struct HunterSentenceWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "HunterSentence", provider: SentenceProvider()) { entry in
            SentenceWidgetView(entry: entry).containerBackground(.fill.tertiary, for: .widget)
        }
        .configurationDisplayName(WidgetCopy.displayName)
        .description(WidgetCopy.description)
        .supportedFamilies([.systemSmall, .systemMedium, .accessoryRectangular, .accessoryInline])
    }
}

@main
struct HunterWidgets: WidgetBundle {
    var body: some Widget { HunterSentenceWidget() }
}
