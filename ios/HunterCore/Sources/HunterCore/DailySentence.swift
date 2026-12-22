import Foundation

/// The answer of `GET /api/extensiones/frase`: today's sentence of the weekday notice and when the Mac made it.
public struct DailySentence: Decodable, Equatable {
    public let frase: String?
    public let hecha: Date?

    public init(frase: String?, hecha: Date?) {
        self.frase = frase
        self.hecha = hecha
    }

    private enum Key: String, CodingKey { case frase, hecha }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Key.self)
        frase = try c.decodeIfPresent(String.self, forKey: .frase)
        if let text = try c.decodeIfPresent(String.self, forKey: .hecha) {
            guard let date = ISO8601DateFormatter().date(from: text) else {
                throw DecodingError.dataCorruptedError(forKey: .hecha, in: c, debugDescription: "not an ISO 8601 time")
            }
            hecha = date
        } else {
            hecha = nil
        }
    }
}
