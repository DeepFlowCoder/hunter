import HunterCore
import SwiftUI

/// Por decidir as a deck: the week's sentence above, one role at a time below. Right is Postular, left Descartar, up
/// En 7 días; each choice waits eight seconds with Deshacer. A role below the apply threshold has no Postular by
/// swipe: its case opens on the Mac's own page, where «Postular de todos modos» and its reason live. A role at a company
/// the person already applied to shows the Mac's warning on its card, and Postular there opens «¿Postular también a
/// esta?» first: only that sheet's yes sends `misma_empresa`.
struct DeckView: View {
    let model: DeckModel
    let openCase: (DeckRole) -> Void

    @State private var drag = CGSize.zero
    @State private var details: DeckRole?
    @State private var confirming: DeckRole?
    @Environment(\.dynamicTypeSize) private var typeSize

    private let commit: CGFloat = 90

    var body: some View {
        VStack(spacing: 0) {
            header
            switch model.state {
            case .loading:
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                    .accessibilityIdentifier("deck-loading")
            case .failed:
                failed
            case .ready:
                deck
            }
        }
        .background(Palette.bg.ignoresSafeArea())
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("deck")
        .task { if model.state == .loading { await model.load() } }
        .sheet(item: $details) { role in
            DeckDetailsView(role: role) {
                details = nil
                openCase(role)
            }
        }
        .sheet(item: $confirming) { role in
            DeckSameCompanySheet(role: role, confirm: {
                confirming = nil
                withAnimation(.easeOut(duration: 0.2)) { model.decide(.apply, sameCompany: true, ref: role.ref) }
            }, cancel: { confirming = nil })
        }
    }

    // MARK: pieces

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(Copy.deckEyebrow.uppercased()).font(Typeface.mono(13, .medium)).foregroundStyle(Palette.muted)
            Text(model.week).font(Typeface.ui(24, .medium, relativeTo: .title2)).foregroundStyle(Palette.fg)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("deck-week")
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20).padding(.top, 12).padding(.bottom, 8)
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    private var failed: some View {
        VStack(spacing: 12) {
            Text(Copy.deckFailed).font(Typeface.ui(15)).foregroundStyle(Palette.muted).multilineTextAlignment(.center)
            Button(Copy.retry) { Task { await model.load() } }.buttonStyle(.hunterFilled)
                .accessibilityIdentifier("deck-retry")
        }
        .padding(.horizontal, 32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var deck: some View {
        VStack(spacing: 8) {
            ZStack {
                if model.queue.cards.isEmpty {
                    done
                } else {
                    let shown = Array(model.queue.cards.prefix(3).enumerated())
                    ForEach(shown.reversed(), id: \.element.ref) { entry in
                        card(entry.element, depth: entry.offset)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .padding(.horizontal, 16)
            notice
            bar
        }
        .padding(.bottom, 8)
    }

    private var done: some View {
        VStack(spacing: 12) {
            Image(systemName: "checkmark.circle").font(.system(size: 40)).foregroundStyle(Palette.apply)
            Text(model.queue.waiting.isEmpty ? Copy.deckDone : Copy.deckRegistering)
                .font(Typeface.ui(18, .medium)).foregroundStyle(Palette.fg).multilineTextAlignment(.center)
            Button(Copy.deckReload) { Task { await model.load() } }.buttonStyle(.hunterQuiet)
                .accessibilityIdentifier("deck-reload")
        }
        .padding(.horizontal, 32)
        .accessibilityIdentifier("deck-done")
    }

    @ViewBuilder
    private func card(_ role: DeckRole, depth: Int) -> some View {
        if depth == 0 {
            DeckCardView(role: role, note: model.notes[role.ref], drag: drag,
                         showWhy: { details = role }, openCase: { openCase(role) })
                .offset(x: drag.width, y: drag.height)
                .rotationEffect(.degrees(Double(drag.width) / 24))
                .gesture(
                    DragGesture(minimumDistance: 12)
                        .onChanged { drag = typeSize.isAccessibilitySize ? CGSize(width: $0.translation.width, height: 0) : $0.translation }
                        .onEnded { finish($0, role: role) }
                )
                .transition(.opacity)
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("deck-card")
        } else {
            DeckCardView(role: role, note: nil, drag: .zero, showWhy: {}, openCase: {})
                .scaleEffect(1 - CGFloat(depth) * 0.04)
                .offset(y: CGFloat(depth) * 10)
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
    }

    private var notice: some View {
        TimelineView(.periodic(from: .now, by: 0.5)) { context in
            HStack(spacing: 12) {
                Text(model.unreachable ? Copy.deckUnreachable : model.notice)
                    .font(Typeface.ui(14)).foregroundStyle(Palette.muted)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("deck-notice")
                if model.queue.undoable(now: context.date) != nil {
                    Button(Copy.deckUndo) { withAnimation { model.undo() } }
                        .font(Typeface.ui(14, .semibold)).foregroundStyle(Palette.bar)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("deck-undo")
                }
            }
            .padding(.horizontal, 20)
            .frame(minHeight: 44)
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
    }

    // At the accessibility sizes the three buttons stack, so no title is cut. The notice and this bar stop growing at the
    // first accessibility size and the header at xxxLarge: past those they would push the buttons off the screen, while
    // the card, which holds the text being read, keeps growing with the person's setting.
    private var bar: some View {
        let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
        return layout {
            barButton(Copy.deckDiscard, "arrow.left", id: "deck-discard") { choose(.discard) }
            barButton(Copy.deckLater, "arrow.up", id: "deck-later") { choose(.later) }
            if model.queue.top?.canApply == false {
                barButton(Copy.deckSeeCase, "doc.text", id: "deck-case", filled: true) {
                    if let role = model.queue.top { openCase(role) }
                }
            } else {
                barButton(Copy.deckApply, "arrow.right", id: "deck-apply", filled: true) { choose(.apply) }
            }
        }
        .padding(.horizontal, 16)
        .disabled(model.queue.cards.isEmpty)
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
    }

    private func barButton(_ title: String, _ icon: String, id: String, filled: Bool = false,
                           action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: icon)
                .font(Typeface.ui(14, .semibold))
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 44)
                .foregroundStyle(filled ? Palette.onApply : Palette.fg)
                .background(RoundedRectangle(cornerRadius: 10).fill(filled ? Palette.apply : Palette.raised))
        }
        .accessibilityIdentifier(id)
    }

    // MARK: gestures

    // Postular on a role the Mac warned about asks first; the sheet's yes is what decides it.
    private func choose(_ choice: DeckChoice) {
        if choice == .apply && model.queue.asksSameCompany {
            confirming = model.queue.top
            return
        }
        withAnimation(.easeOut(duration: 0.2)) { model.decide(choice) }
    }

    private func finish(_ value: DragGesture.Value, role: DeckRole) {
        let x = value.translation.width, y = value.translation.height
        let px = value.predictedEndTranslation.width, py = value.predictedEndTranslation.height
        let horizontal = abs(x) >= abs(y)
        // At the accessibility sizes the card scrolls under the finger: a vertical drag is that scroll, never a deferral.
        if typeSize.isAccessibilitySize && !horizontal { return spring() }
        let far = horizontal ? max(abs(x), abs(px) / 3) : max(abs(y), abs(py) / 3)
        var choice: DeckChoice?
        if far > commit {
            if horizontal { choice = x > 0 ? DeckChoice.apply : DeckChoice.discard } else if y < 0 { choice = DeckChoice.later }
        }
        guard let choice else { return spring() }
        if choice == .apply && !role.canApply {
            model.decide(.apply)  // sets the card's sentence and the haptic; nothing is decided
            return spring()
        }
        if choice == .apply && model.queue.asksSameCompany {
            choose(.apply)
            return spring()
        }
        drag = .zero
        choose(choice)
    }

    private func spring() {
        withAnimation(.spring(response: 0.3, dampingFraction: 0.75)) { drag = .zero }
    }
}

/// One role as a card: its title and score, where and what it pays, what the role does in the posting's own words, the
/// reason with its caution and the chips. The ruler and the criteria wait behind «Ver por qué».
struct DeckCardView: View {
    let role: DeckRole
    let note: String?
    let drag: CGSize
    let showWhy: () -> Void
    let openCase: () -> Void

    @Environment(\.dynamicTypeSize) private var typeSize

    // A sentence on the card takes the room of the posting's text and the chips. Where that still does not fit, at the
    // accessibility sizes, the card's content scrolls inside the card, so the text keeps the person's size, nothing is cut
    // and the bar below stays on screen.
    private var crowded: Bool { note != nil || !role.sameWarning.isEmpty }

    var body: some View {
        Group {
            if typeSize.isAccessibilitySize {
                ScrollView { content }
            } else {
                content
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(RoundedRectangle(cornerRadius: 14).fill(Palette.card))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(Palette.line, lineWidth: 1))
        .overlay(alignment: .topLeading) {
            if role.canApply { stamp(Copy.deckApply, Palette.apply, drag.width / 120).padding(16) }
        }
        .overlay(alignment: .topTrailing) { stamp(Copy.deckDiscard, Palette.err, -drag.width / 120).padding(16) }
        .overlay(alignment: .top) { stamp(Copy.deckLater, Palette.consider, -drag.height / 120).padding(16) }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 12) {
                Text(role.title).font(Typeface.ui(18, .semibold, relativeTo: .headline)).foregroundStyle(Palette.fg)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .accessibilityIdentifier("deck-title")
                ScoreBadge(score: role.score, verdict: role.verdict, label: role.verdictLabel)
            }
            if !role.meta.isEmpty {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(role.meta.enumerated()), id: \.offset) { entry in
                        Text(entry.element).font(Typeface.ui(14)).foregroundStyle(Palette.muted)
                            .accessibilityIdentifier("deck-meta-\(entry.offset)")
                    }
                }
            }
            if !role.what.isEmpty {
                Text(role.what).font(Typeface.ui(15)).foregroundStyle(Palette.fg).lineLimit(crowded ? 2 : 4)
            }
            Text(reasonLine).font(Typeface.ui(14)).foregroundStyle(Palette.muted)
            chips
            if !role.sameWarning.isEmpty {
                careBox(role.sameWarning, id: "deck-same-warning").lineLimit(typeSize.isAccessibilitySize ? nil : 5)
            }
            if let note {
                careBox(note, id: "deck-card-note")
            }
            Spacer(minLength: 0)
            // Ver el caso is the bar's third button on a card that cannot apply: one place, not two.
            HStack(spacing: 16) {
                Button(Copy.deckWhy, action: showWhy).accessibilityIdentifier("deck-why")
                if role.canApply {
                    Button(Copy.deckSeeCase, action: openCase).accessibilityIdentifier("deck-see-case")
                }
            }
            .font(Typeface.ui(14, .semibold)).foregroundStyle(Palette.bar)
            .frame(minHeight: 44)
        }
        .padding(18)
    }

    private var reasonLine: String {
        let reason = role.reason
        return role.caution.isEmpty ? reason : reason + ". " + Copy.deckCaution + ": " + role.caution + "."
    }

    private var shownChips: [String] { crowded ? Array(role.chips.prefix(1)) : role.chips }

    // What the Mac says before or after a decision is care, not error: nothing here went wrong, the person decides.
    private func careBox(_ text: String, id: String) -> some View {
        Text(text).font(Typeface.ui(14)).foregroundStyle(Palette.considerInk)
            .fixedSize(horizontal: false, vertical: true)
            .padding(10).frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 6).fill(Palette.considerSoft))
            .accessibilityIdentifier(id)
    }

    // Stacked, never a horizontal scroll: a scroll view under the finger would take the swipe away from the card.
    private var chips: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                VerdictChip(verdict: role.verdict, label: role.verdictLabel)
                Text(Copy.deckOutOf100 + " · " + role.source).font(Typeface.ui(13)).foregroundStyle(Palette.muted)
            }
            ForEach(Array(shownChips.enumerated()), id: \.offset) { entry in
                let warns = role.warns(entry.element)
                // The web's .chip.is-warn: consider-ink on consider-soft.
                Text(entry.element).font(Typeface.ui(13)).foregroundStyle(warns ? Palette.considerInk : Palette.fg)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 8).padding(.vertical, 3)
                    .background(RoundedRectangle(cornerRadius: 6).fill(warns ? Palette.considerSoft : Palette.sunken))
                    .accessibilityIdentifier(warns ? "deck-chip-warn" : "deck-chip")
            }
        }
    }

    @ViewBuilder
    private func stamp(_ text: String, _ color: Color, _ amount: CGFloat) -> some View {
        Text(text.uppercased()).font(Typeface.mono(13, .bold)).foregroundStyle(color)
            .padding(.horizontal, 8).padding(.vertical, 4)
            .overlay(RoundedRectangle(cornerRadius: 6).stroke(color, lineWidth: 2))
            .opacity(Double(min(max(amount, 0), 1)))
            .accessibilityHidden(true)
    }
}

/// The score in its square: the tint follows the verdict (bien, ojo, neutral), as the web card's.
struct ScoreBadge: View {
    let score: Int
    let verdict: String
    let label: String

    var body: some View {
        Text("\(score)").font(Typeface.ui(18, .semibold)).monospacedDigit()
            .foregroundStyle(ink)
            .frame(minWidth: 44, minHeight: 44)
            .background(RoundedRectangle(cornerRadius: 10).fill(fill))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(label) \(score)")
            .accessibilityIdentifier("deck-score")
    }

    private var fill: Color { verdict == "APPLY" ? Palette.chip : verdict == "CONSIDER" ? Palette.considerSoft : Palette.raised }
    private var ink: Color { verdict == "APPLY" ? Palette.bar : verdict == "CONSIDER" ? Palette.considerInk : Palette.muted }
}

struct VerdictChip: View {
    let verdict: String
    let label: String

    var body: some View {
        Text(label).font(Typeface.ui(13, .medium))
            .foregroundStyle(verdict == "APPLY" ? Palette.bar : verdict == "CONSIDER" ? Palette.considerInk : Palette.muted)
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background(RoundedRectangle(cornerRadius: 6).fill(
                verdict == "APPLY" ? Palette.chip : verdict == "CONSIDER" ? Palette.considerSoft : Palette.raised))
    }
}

/// «Ver por qué»: the score on its ruler with the profile's two thresholds, then the criteria and what changed after
/// them, all as the Mac scored it.
struct DeckDetailsView: View {
    let role: DeckRole
    let openCase: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text(role.title).font(Typeface.ui(18, .semibold, relativeTo: .headline)).foregroundStyle(Palette.fg)
                ruler
                Text(role.criteria.title.uppercased()).font(Typeface.mono(13, .medium)).foregroundStyle(Palette.muted)
                ForEach(role.criteria.rows) { row in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(row.label).font(Typeface.ui(14)).foregroundStyle(Palette.fg)
                            Spacer()
                            Text("\(row.pointsText) de \(row.maxText)").font(Typeface.mono(13))
                                .foregroundStyle(row.weak ? Palette.considerInk : Palette.muted)
                        }
                        Capsule().fill(Palette.track).frame(height: 6)
                            .overlay(alignment: .leading) {
                                GeometryReader { proxy in
                                    Capsule().fill(row.weak ? Palette.consider : Palette.bar)
                                        .frame(width: proxy.size.width * CGFloat(row.max > 0 ? min(max(row.points / row.max, 0), 1) : 0))
                                }
                            }
                    }
                }
                if !role.adjustments.isEmpty {
                    Text(Copy.deckAdjustments + ": " + role.adjustments.joined(separator: " · "))
                        .font(Typeface.ui(14)).foregroundStyle(Palette.muted)
                }
                ForEach(role.criteria.quotes) { quote in
                    Text("\(quote.label): «\(quote.quote)»").font(Typeface.ui(14)).foregroundStyle(Palette.muted)
                }
                ForEach(role.criteria.notes, id: \.self) { note in
                    Text(note).font(Typeface.ui(14)).foregroundStyle(Palette.muted)
                }
                Button(Copy.deckSeeCase, action: openCase).buttonStyle(.hunterFilled)
                    .accessibilityIdentifier("deck-details-case")
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(Palette.bg.ignoresSafeArea())
        .presentationDetents([.medium, .large])
        .accessibilityIdentifier("deck-details")
    }

    private var ruler: some View {
        let apply = CGFloat(min(max(role.thresholds.apply, 0), 100)) / 100
        let consider = CGFloat(min(max(role.thresholds.consider, 0), 100)) / 100
        let score = CGFloat(min(max(role.score, 0), 100)) / 100
        return VStack(alignment: .leading, spacing: 4) {
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule().fill(Palette.track).frame(height: 8)
                    Capsule().fill(role.verdict == "CONSIDER" ? Palette.consider : role.verdict == "APPLY" ? Palette.bar : Palette.muted)
                        .frame(width: proxy.size.width * score, height: 8)
                    Rectangle().fill(Palette.fg).frame(width: 2, height: 16).offset(x: proxy.size.width * consider)
                    Rectangle().fill(Palette.fg).frame(width: 2, height: 16).offset(x: proxy.size.width * apply)
                }
            }
            .frame(height: 16)
            Text("\(role.score) de 100 · \(Copy.deckConsiderFrom) \(Self.number(role.thresholds.consider)) · \(Copy.deckApplyFrom) \(Self.number(role.thresholds.apply))")
                .font(Typeface.mono(13)).foregroundStyle(Palette.muted)
        }
        .accessibilityElement(children: .combine)
    }

    static func number(_ value: Double) -> String {
        value == value.rounded() ? String(Int(value)) : String(format: "%.1f", value)
    }
}

/// «¿Postular también a esta?»: the Mac's warning in its own words, then the one yes that sends `misma_empresa` for
/// this role. The Mac checks it again, as it does for the web's checkbox.
struct DeckSameCompanySheet: View {
    let role: DeckRole
    let confirm: () -> Void
    let cancel: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text(Copy.deckSameTitle).font(Typeface.ui(18, .semibold, relativeTo: .headline)).foregroundStyle(Palette.fg)
                    .accessibilityIdentifier("deck-same-title")
                Text(role.sameWarning).font(Typeface.ui(15)).foregroundStyle(Palette.fg)
                    .fixedSize(horizontal: false, vertical: true)
                Button(Copy.deckSameYes, action: confirm).buttonStyle(.hunterFilled)
                    .accessibilityIdentifier("deck-same-yes")
                Button(Copy.cancel, action: cancel).buttonStyle(.hunterQuiet)
                    .accessibilityIdentifier("deck-same-cancel")
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(Palette.bg.ignoresSafeArea())
        .presentationDetents([.medium, .large])
        .accessibilityIdentifier("deck-same-sheet")
    }
}
