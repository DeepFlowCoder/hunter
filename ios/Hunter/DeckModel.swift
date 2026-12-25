import Foundation
import HunterCore
import Observation
import UIKit

/// Por decidir: the cards the Mac deals, the decisions waiting their eight seconds and the requests that carry them.
/// Every gate, the same-company confirmation and the once-only rule of an `envio` stay on the Mac; this only sends
/// what the person chose, in the order chosen, and brings a refused card back with the Mac's sentence.
@MainActor
@Observable
final class DeckModel {
    enum State: Equatable { case loading, ready, failed }

    private(set) var state: State = .loading
    private(set) var queue = DeckQueue(cards: [], wait: 8)
    private(set) var week = ""
    private(set) var total = 0
    /// What the last press did, or the Mac's sentence for what it did not accept.
    private(set) var notice = ""
    /// The Mac's sentence for a card that came back, by the role's ref.
    private(set) var notes: [String: String] = [:]
    /// The Mac did not answer the last request; the decisions wait and go again.
    private(set) var unreachable = false

    private var csrf = ""
    private var sending = false
    private var retries = 0
    private let client: DeckClient
    private let onOutage: () -> Void
    private let onUnpaired: () -> Void

    init(client: DeckClient, onOutage: @escaping () -> Void, onUnpaired: @escaping () -> Void) {
        self.client = client
        self.onOutage = onOutage
        self.onUnpaired = onUnpaired
    }

    // MARK: reading the deck

    func load() async {
        do {
            apply(try await client.fetch())
        } catch DeckClientError.outage {
            onOutage()
        } catch DeckClientError.unpaired {
            onUnpaired()
        } catch {
            if state == .loading { state = .failed }
        }
    }

    private func apply(_ page: DeckPage) {
        csrf = page.csrf
        week = page.week
        total = page.total
        if queue.waiting.isEmpty {
            queue = DeckQueue(cards: page.roles, wait: TimeInterval(page.waitMs) / 1000)
        } else {
            queue.reload(page.roles)
        }
        state = .ready
    }

    // MARK: deciding

    /// The top card leaves with `choice`. A right swipe on a role the Mac does not offer Postular for by swipe sends
    /// nothing: its sentence shows on the card and its case is one tap away.
    ///
    /// Postular on a role the Mac warned about (an earlier application at the same company) goes only with
    /// `sameCompany`, the yes of its sheet; without it nothing is decided and the view asks first.
    /// `ref` is the role the sheet asked about: if another card is on top by the time of the yes, nothing is decided.
    func decide(_ choice: DeckChoice, sameCompany: Bool = false, ref: String? = nil) {
        guard let role = queue.top else { return }
        if let ref, ref != role.ref { return }
        if choice == .apply && queue.asksSameCompany && !sameCompany { return }
        guard let decision = queue.decide(choice, now: Date(), sameCompany: sameCompany, ref: ref) else {
            notes[role.ref] = role.gate.isEmpty ? Copy.deckOpenCase : role.gate + " " + Copy.deckOpenCase
            Haptics.refused()
            return
        }
        notes[role.ref] = nil
        notice = "\(Self.verb(choice)): \(Self.name(decision.role))."
        Haptics.decided(choice)
        retries = 0
        let wait = queue.wait
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(wait))
            await self?.pump()
        }
    }

    func undo() {
        guard queue.undo(now: Date()) != nil else { return }
        notice = Copy.deckUndone
        Haptics.undone()
    }

    static func verb(_ choice: DeckChoice) -> String {
        switch choice {
        case .apply: return Copy.deckVerbApply
        case .discard: return Copy.deckVerbDiscard
        case .later: return Copy.deckVerbLater
        }
    }

    static func name(_ role: DeckRole) -> String {
        [role.company, role.title].filter { !$0.isEmpty }.joined(separator: " — ")
    }

    // MARK: sending

    /// Sends the due decisions, from the front up to the first still waiting, one request at a time.
    func pump() async {
        guard !sending else { return }
        let batch = queue.due(now: Date())
        guard !batch.isEmpty else { return }
        sending = true
        await deliver(batch)
        sending = false
        if retries == 0 { await pump() }
    }

    /// Leaving the app: every decision not yet answered goes now, in the order chosen, and the deck is read again on return.
    func flushNow() async {
        let task = UIApplication.shared.beginBackgroundTask(withName: "hunterDeckFlush")
        defer { UIApplication.shared.endBackgroundTask(task) }
        var waited = 0
        while sending && waited < 30 {
            try? await Task.sleep(for: .milliseconds(100))
            waited += 1
        }
        let batch = queue.everything
        guard !batch.isEmpty, !sending else { return }
        sending = true
        await deliver(batch)
        sending = false
    }

    private func deliver(_ batch: [DeckDecision]) async {
        queue.send(batch)
        guard let results = await ask(batch) else {
            queue.lost()
            unreachable = true
            retries += 1
            if retries <= 5 {
                Task { [weak self] in
                    try? await Task.sleep(for: .seconds(5))
                    await self?.pump()
                }
            }
            return
        }
        unreachable = false
        retries = 0
        let refusals = queue.answered(batch, results)
        if let accepted = results.last(where: { $0.ok }) { notice = accepted.message }
        for refusal in refusals { await bringBack(refusal) }
    }

    /// One request, sent again at most twice: an answer that was lost is answered by the Mac with its first answer
    /// (the same `envio` ids), so a second try never decides twice. A token that expired decided nothing.
    private func ask(_ batch: [DeckDecision]) async -> [DeckResult]? {
        for _ in 0..<3 {
            do {
                return try await client.send(batch, csrf: csrf)
            } catch DeckClientError.stale {
                do {
                    csrf = try await client.fetch().csrf
                } catch DeckClientError.unpaired {
                    onUnpaired()
                    return nil
                } catch {
                    return nil
                }
            } catch DeckClientError.outage, DeckClientError.closed {
                return nil
            } catch {
                continue
            }
        }
        return nil
    }

    /// A refused card comes back as the Mac deals it now, with the Mac's sentence; when the Mac no longer lists the
    /// role, only the sentence stays.
    private func bringBack(_ refusal: DeckRefusal) async {
        var role = refusal.decision.role
        do {
            let page = try await client.fetch(key: role.key)
            csrf = page.csrf
            guard let fresh = page.roles.first else {
                notice = refusal.message + " " + Copy.deckNoLongerListed
                Haptics.refused()
                return
            }
            role = fresh
        } catch {
            // The card as it was: its sentence matters more than its newest score.
        }
        queue.restore(role)
        notes[role.ref] = role.note(forRefusal: refusal.message)
        notice = Copy.deckRefused
        Haptics.refused()
    }
}

@MainActor
enum Haptics {
    static func decided(_ choice: DeckChoice) {
        switch choice {
        case .apply: UINotificationFeedbackGenerator().notificationOccurred(.success)
        case .discard: UIImpactFeedbackGenerator(style: .rigid).impactOccurred()
        case .later: UIImpactFeedbackGenerator(style: .light).impactOccurred()
        }
    }

    static func refused() { UINotificationFeedbackGenerator().notificationOccurred(.warning) }

    static func undone() { UISelectionFeedbackGenerator().selectionChanged() }
}
