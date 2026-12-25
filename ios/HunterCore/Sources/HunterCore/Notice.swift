import Foundation

/// The daily notice on the phone. The push Apple delivers holds only a fixed placeholder body (tooling/apns.py BODY);
/// the notification extension asks the Mac for today's sentence and, when it gets one, puts it in the body. Pure so
/// both targets and the tests share it.
public enum Notice {
    /// Whether the Mac's answer to switching notices on says it holds an Apple key; false when it does not or the
    /// answer cannot be read.
    public static func hasKey(data: Data?) -> Bool {
        guard let data, let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return false }
        return object["llave"] as? Bool == true
    }

    /// The extension's request for the sentence, to be signed with the extensions key (MacLink); a short wait because
    /// the system gives the extension about thirty seconds.
    public static func sentenceRequest(endpoint: Endpoint) -> URLRequest {
        var request = URLRequest(url: endpoint.sentence, timeoutInterval: 10)
        request.httpMethod = "GET"
        return request
    }

    /// Ends every notice: what the notice leaves out is in the app, behind Face ID.
    public static let wayIn = "Abre Hunter para ver más"

    /// The notice shows on the lock screen and cannot change once the phone unlocks, so it holds only the pieces of
    /// the sentence SentenceParts marks safe (counts, never a company or a date of one), then `wayIn`.
    public static func lockScreenText(_ sentence: String) -> String {
        (SentenceParts.split(sentence).filter { !$0.sensitive }.map(\.text) + [wayIn]).joined(separator: " · ")
    }

    /// Body for the Mac's answer: its sentence's lock-screen text when the Mac answered 200 with one, otherwise
    /// `current` unchanged.
    public static func body(current: String, status: Int?, data: Data?) -> String {
        guard status == 200, let data, let answer = try? JSONDecoder().decode(DailySentence.self, from: data),
              let sentence = answer.frase?.trimmingCharacters(in: .whitespacesAndNewlines), !sentence.isEmpty else {
            return current
        }
        return lockScreenText(sentence)
    }

    /// The device token as the Mac stores it: lowercase hex.
    public static func hex(_ token: Data) -> String {
        token.map { String(format: "%02x", $0) }.joined()
    }

    /// A POST to one of the Mac's notice routes, to be signed with the extensions key (MacLink).
    public static func post(_ url: URL, json: [String: String] = [:]) -> URLRequest {
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: json)
        return request
    }
}
