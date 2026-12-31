import Foundation

/// One role of Por decidir exactly as the Mac's `/telefono/decidir.json` gives it (tooling/deck_ui.py `card_data`).
/// The app draws these fields and decides nothing about them: the score, verdict, thresholds and criteria are the
/// Mac's own, taken from the same scoring the web deck shows.
public struct DeckRole: Codable, Equatable, Identifiable {
    public struct Thresholds: Codable, Equatable {
        public let consider: Double
        public let apply: Double
        public init(consider: Double, apply: Double) { self.consider = consider; self.apply = apply }
    }

    public struct Row: Codable, Equatable, Identifiable {
        public let label: String
        public let points: Double
        public let max: Double
        public let pointsText: String
        public let maxText: String
        public let weak: Bool
        public var id: String { label }
        public init(label: String, points: Double, max: Double, pointsText: String, maxText: String, weak: Bool) {
            self.label = label; self.points = points; self.max = max
            self.pointsText = pointsText; self.maxText = maxText; self.weak = weak
        }
    }

    public struct Quote: Codable, Equatable, Identifiable {
        public let label: String
        public let quote: String
        public var id: String { label }
        public init(label: String, quote: String) { self.label = label; self.quote = quote }
    }

    public struct Criteria: Codable, Equatable {
        public let title: String
        public let notes: [String]
        public let quotes: [Quote]
        public let rows: [Row]
        public init(title: String, notes: [String], quotes: [Quote], rows: [Row]) {
            self.title = title; self.notes = notes; self.quotes = quotes; self.rows = rows
        }
    }

    /// The short name every request uses for the role (a digest of its key).
    public let ref: String
    public let key: String
    public let title: String
    public let company: String
    /// Company and place, then modality and pay: only what the posting gives.
    public let meta: [String]
    public let what: String
    public let score: Int
    /// APPLY, CONSIDER or SKIP.
    public let verdict: String
    public let verdictLabel: String
    public let source: String
    public let thresholds: Thresholds
    public let reason: String
    public let caution: String
    public let criteria: Criteria
    public let adjustments: [String]
    public let chips: [String]
    /// The chips the web draws as warnings, by their text: a posting that may be closed or is gone, a company already
    /// applied to. Optional because a Mac older than this field sends none, and its deck must still open.
    public let warnChips: [String]?
    public let sameWarning: String
    /// Whether Postular may go by a swipe: only a role above the apply threshold. Any other goes through its case.
    public let canApply: Bool
    /// What stands between the role and Postular, in the Mac's words; empty when nothing does.
    public let gate: String

    public var id: String { ref }

    /// The sentence a refused card shows. The Mac's refusal for a role it already warned about is that warning plus a
    /// checkbox instruction the app has no checkbox for: the card carries the warning and its own sheet asks, so the
    /// sentence is left out. Any other refusal is shown as the Mac gave it.
    public func note(forRefusal message: String) -> String? {
        !sameWarning.isEmpty && message.hasPrefix(sameWarning) ? nil : message
    }

    /// Whether the card draws this chip in the warning colours, as the web does.
    public func warns(_ chip: String) -> Bool {
        warnChips?.contains(chip) ?? false
    }

    public init(ref: String, key: String, title: String, company: String = "", meta: [String] = [], what: String = "",
                score: Int, verdict: String, verdictLabel: String, source: String = "por reglas",
                thresholds: Thresholds, reason: String = "", caution: String = "",
                criteria: Criteria = Criteria(title: "", notes: [], quotes: [], rows: []),
                adjustments: [String] = [], chips: [String] = [], warnChips: [String]? = nil, sameWarning: String = "",
                canApply: Bool, gate: String = "") {
        self.ref = ref; self.key = key; self.title = title; self.company = company; self.meta = meta
        self.what = what; self.score = score; self.verdict = verdict; self.verdictLabel = verdictLabel
        self.source = source; self.thresholds = thresholds; self.reason = reason; self.caution = caution
        self.criteria = criteria; self.adjustments = adjustments; self.chips = chips; self.warnChips = warnChips
        self.sameWarning = sameWarning; self.canApply = canApply; self.gate = gate
    }
}

/// The whole answer of `/telefono/decidir.json`.
public struct DeckPage: Codable, Equatable {
    /// The week's sentence, which sits above the deck.
    public let week: String
    /// The session's token, which the decisions carry to `/disposicion`.
    public let csrf: String
    public let waitMs: Int
    public let total: Int
    public let roles: [DeckRole]

    public static func decode(_ data: Data) throws -> DeckPage {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(DeckPage.self, from: data)
    }
}
