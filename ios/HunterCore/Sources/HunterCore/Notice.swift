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

    /// Body for the Mac's answer: its sentence when the Mac answered 200 with one, otherwise `current` unchanged.
    public static func body(current: String, status: Int?, data: Data?) -> String {
        guard status == 200, let data, let answer = try? JSONDecoder().decode(DailySentence.self, from: data),
              let sentence = answer.frase?.trimmingCharacters(in: .whitespacesAndNewlines), !sentence.isEmpty else {
            return current
        }
        return sentence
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
