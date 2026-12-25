import Foundation

public enum DeckChoice: String, Equatable {
    case apply = "aplicar"
    case discard = "descartar"
    case later = "despues"
}

/// A decision made by a gesture. It exists from the gesture on, waits its seconds (Deshacer takes it back) and then
/// goes to the Mac. `id` is its `envio`: the Mac answers the same id with its first answer, so a lost answer that is
/// sent again never decides twice. `sameCompany` is the person's «Sí, postular también a esta», given on the sheet of
/// a role whose company they already applied to; it rides only with that decision, and the Mac checks it again.
public struct DeckDecision: Equatable, Identifiable {
    public let id: String
    public let role: DeckRole
    public let choice: DeckChoice
    public let decidedAt: Date
    public let sameCompany: Bool
}

/// One answer of the Mac to one decision (`/disposicion` with `Accept: application/json`). Its keys are the web
/// deck's own.
public struct DeckResult: Decodable, Equatable {
    public let ok: Bool
    public let message: String
    public let warned: Bool

    enum CodingKeys: String, CodingKey {
        case ok
        case message = "mensaje"
        case warned = "aviso"
    }

    public init(ok: Bool, message: String, warned: Bool = false) {
        self.ok = ok; self.message = message; self.warned = warned
    }
}

public struct DeckAnswer: Decodable, Equatable {
    public let results: [DeckResult]

    enum CodingKeys: String, CodingKey { case results = "resultados" }

    public static func decode(_ data: Data) throws -> DeckAnswer { try JSONDecoder().decode(DeckAnswer.self, from: data) }
}

/// A decision the Mac refused, with its sentence: its card comes back.
public struct DeckRefusal: Equatable {
    public let decision: DeckDecision
    public let message: String
}

/// The deck's own state, with no screen and no network: the cards, the decisions waiting their seconds in the order
/// chosen, and the one request on its way. Port of the web deck's sender (tooling/deck_ui.py `hunterSender`): every
/// decision not yet answered waits here in the order chosen; once its wait is over it is due; one request carries the
/// due ones from the front, up to the first still waiting, so the order chosen is the order sent.
public struct DeckQueue: Equatable {
    public private(set) var cards: [DeckRole]
    public private(set) var waiting: [DeckDecision] = []
    public private(set) var onTheWire: [DeckDecision] = []
    public let wait: TimeInterval

    public init(cards: [DeckRole], wait: TimeInterval) {
        self.cards = cards
        self.wait = wait
    }

    public var top: DeckRole? { cards.first }

    /// Replaces the cards with the Mac's current ones, keeping out any role whose decision is still waiting or on its way.
    public mutating func reload(_ fresh: [DeckRole]) {
        let decided = Set(waiting.map { $0.role.ref })
        cards = fresh.filter { !decided.contains($0.ref) }
    }

    /// Whether Postular on the top card must first ask «¿Postular también a esta?»: the Mac told the card about an
    /// earlier application at the same company, and the role is one a swipe may apply to at all.
    public var asksSameCompany: Bool {
        guard let role = cards.first else { return false }
        return role.canApply && !role.sameWarning.isEmpty
    }

    /// The top card leaves with `choice`. Postular on a role the Mac does not offer it for by a swipe decides nothing
    /// (its case is where the reason lives), nor does Postular on a same-company role without `sameCompany` (only the
    /// sheet's yes gives it), and nothing happens without a card. `ref` names the role the person was asked about
    /// (the sheet's): when another card is on top by then, a refused one put back or the deck read again, nothing is
    /// decided, so a yes never reaches a role it was not given for.
    @discardableResult
    public mutating func decide(_ choice: DeckChoice, now: Date, id: String = UUID().uuidString,
                                sameCompany: Bool = false, ref: String? = nil) -> DeckDecision? {
        guard let role = cards.first else { return nil }
        if let ref, ref != role.ref { return nil }
        if choice == .apply && !role.canApply { return nil }
        if choice == .apply && !role.sameWarning.isEmpty && !sameCompany { return nil }
        cards.removeFirst()
        let decision = DeckDecision(id: id, role: role, choice: choice, decidedAt: now,
                                    sameCompany: choice == .apply && sameCompany && !role.sameWarning.isEmpty)
        waiting.append(decision)
        return decision
    }

    /// The newest decision still inside its wait and not yet on its way: the one Deshacer brings back.
    public func undoable(now: Date) -> DeckDecision? {
        guard let last = waiting.last, !isOnTheWire(last), now < last.decidedAt.addingTimeInterval(wait) else { return nil }
        return last
    }

    @discardableResult
    public mutating func undo(now: Date) -> DeckDecision? {
        guard let decision = undoable(now: now) else { return nil }
        waiting.removeLast()
        cards.insert(decision.role, at: 0)
        return decision
    }

    /// The decisions to send now: those from the front whose wait is over, up to the first still waiting. Empty while
    /// a request is on its way, because one request goes at a time.
    public func due(now: Date) -> [DeckDecision] {
        guard onTheWire.isEmpty else { return [] }
        var batch: [DeckDecision] = []
        for decision in waiting {
            if now < decision.decidedAt.addingTimeInterval(wait) { break }
            batch.append(decision)
        }
        return batch
    }

    /// Every decision not yet answered, the due and the waiting alike, in the order chosen: what leaving the app sends.
    public var everything: [DeckDecision] { onTheWire.isEmpty ? waiting : [] }

    public mutating func send(_ batch: [DeckDecision]) { onTheWire = batch }

    /// The request ended without an answer: its decisions stay, still due, to be sent again with the same ids.
    public mutating func lost() { onTheWire = [] }

    /// The Mac's answer, one result per decision. Answered decisions leave; the refused ones are returned so their
    /// cards can come back with the Mac's sentence.
    public mutating func answered(_ batch: [DeckDecision], _ results: [DeckResult]) -> [DeckRefusal] {
        let ids = Set(batch.map { $0.id })
        waiting.removeAll { ids.contains($0.id) }
        onTheWire = []
        return zip(batch, results).filter { !$0.1.ok }.map { DeckRefusal(decision: $0.0, message: $0.1.message) }
    }

    /// A refused role's card put back on top, as the Mac deals it now.
    public mutating func restore(_ role: DeckRole) {
        cards.removeAll { $0.ref == role.ref }
        cards.insert(role, at: 0)
    }

    private func isOnTheWire(_ decision: DeckDecision) -> Bool { onTheWire.contains { $0.id == decision.id } }
}

/// The request body of a batch: the web deck's own `csrf` and `lote` form fields, each decision naming its role by the
/// short ref with its `envio` id.
public enum DeckWire {
    /// `misma_empresa` is one of the keys the Mac accepts in each entry (decidir_ui.LOTE_FIELDS); it is present only
    /// on a decision whose person confirmed it, never as an empty value.
    private struct Entry: Encodable {
        let r: String
        let d: String
        let envio: String
        let misma_empresa: String?
    }

    public static func lote(_ batch: [DeckDecision]) throws -> String {
        let entries = batch.map { Entry(r: $0.role.ref, d: $0.choice.rawValue, envio: $0.id, misma_empresa: $0.sameCompany ? "1" : nil) }
        return String(decoding: try JSONEncoder().encode(entries), as: UTF8.self)
    }

    public static func body(csrf: String, batch: [DeckDecision]) throws -> Data {
        let text = "csrf=\(escape(csrf))&lote=\(escape(try lote(batch)))"
        return Data(text.utf8)
    }

    private static func escape(_ value: String) -> String {
        value.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
    }
}
