import Foundation

/// One piece of the notice's sentence, separated by « · ».
public struct SentencePart: Equatable {
    public let text: String
    /// Names a company or a date of one: hidden while the iPhone is locked.
    public let sensitive: Bool

    public init(text: String, sensitive: Bool) {
        self.text = text
        self.sensitive = sensitive
    }
}

public enum SentenceParts {
    /// Only these pieces, which hold counts and no name, show on a locked iPhone (the shapes of
    /// `tooling/daily_notice.py`'s `summary`). Anything else counts as sensitive, so a new piece in the Mac's sentence
    /// stays hidden until it is listed here.
    static let safePatterns = [
        "^Va bien$", "^[0-9]+ se atoraron$", "^[0-9]+ decisión$", "^[0-9]+ decisiones$",
        "^[0-9]+ respondió$", "^[0-9]+ respondieron$",
    ]

    public static func split(_ sentence: String) -> [SentencePart] {
        sentence.components(separatedBy: " · ")
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
            .map { piece in
                let safe = safePatterns.contains { piece.range(of: $0, options: .regularExpression) != nil }
                return SentencePart(text: piece, sensitive: !safe)
            }
    }
}
