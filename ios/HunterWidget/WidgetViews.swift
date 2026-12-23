import HunterCore
import SwiftUI
import WidgetKit

struct SentenceEntry: TimelineEntry {
    let date: Date
    let content: WidgetContent
}

/// The widget's own words. It shows today's sentence and nothing that counts the person: no badge, no streak.
enum WidgetCopy {
    static let name = "Hunter"
    static let macSilent = "Tu Mac no contesta"
    static let unpaired = "Abre Hunter para emparejar tu Mac."
    static let noNoticeWeekend = "Fin de semana: sin aviso."
    static let noNoticeWeekday = "Aún no hay aviso de hoy."
    static let displayName = "Frase del día"
    static let description = "La frase del aviso de la mañana. Toca para abrir Decidir."
    static let locale = Locale(identifier: "es_MX")
}

/// Drawn from a family value, not the environment, so a snapshot test can render each size.
struct SentenceWidgetContent: View {
    let content: WidgetContent
    let family: WidgetFamily

    var body: some View {
        Group {
            switch family {
            case .accessoryInline: inline
            case .accessoryRectangular: rectangular
            default: card(large: family != .systemSmall)
            }
        }
        .environment(\.locale, WidgetCopy.locale)
        .widgetURL(URL(string: "hunter://decidir"))
    }

    // MARK: the pieces of a sentence

    private var parts: [SentencePart] {
        switch content {
        case .sentence(let text, _), .lastKnown(let text, _): return SentenceParts.split(text)
        case .noNotice(let weekend):
            return [SentencePart(text: weekend ? WidgetCopy.noNoticeWeekend : WidgetCopy.noNoticeWeekday, sensitive: false)]
        case .macSilent: return [SentencePart(text: WidgetCopy.macSilent, sensitive: false)]
        case .unpaired: return [SentencePart(text: WidgetCopy.unpaired, sensitive: false)]
        }
    }

    @ViewBuilder
    private var footer: some View {
        switch content {
        case .sentence(_, let made):
            Text("Aviso de las \(made, format: .dateTime.hour().minute())")
        case .lastKnown(_, let made):
            Text("Último aviso: \(made, format: .dateTime.weekday(.abbreviated).hour().minute())")
        default:
            EmptyView()
        }
    }

    // MARK: sizes

    private func card(large: Bool) -> some View {
        VStack(alignment: .leading, spacing: large ? 6 : 4) {
            Text(WidgetCopy.name).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
                Text(part.text)
                    .font(large ? .title3 : .callout)
                    .lineLimit(large ? 2 : 3)
                    .minimumScaleFactor(0.8)
                    .privacySensitive(part.sensitive)
            }
            Spacer(minLength: 0)
            footer.font(.caption2).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var rectangular: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(WidgetCopy.name).font(.caption2.weight(.semibold)).widgetAccentable()
            ForEach(Array(parts.prefix(3).enumerated()), id: \.offset) { _, part in
                Text(part.text).font(.caption).lineLimit(1).privacySensitive(part.sensitive)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var inline: some View {
        Text(parts.map(\.text).joined(separator: " · "))
            .privacySensitive(parts.contains { $0.sensitive })
    }
}

struct SentenceWidgetView: View {
    let entry: SentenceEntry
    @Environment(\.widgetFamily) private var family

    var body: some View { SentenceWidgetContent(content: entry.content, family: family) }
}
