import Foundation

/// What `busqueda --apns` reads on stdin (tooling/apns.py `request`): the key's ids, the device tokens and the fixed
/// payload. The only address a push ever goes to is `anfitrion`; a request naming another one is refused whole.
/// Pure on purpose, like ApnsFirma.
struct ApnsPedido: Equatable {
    static let anfitrion = "api.push.apple.com"
    static let tema = "io.github.deepflowcoder.hunter"

    let claveId: String
    let equipo: String
    let servicio: String
    let cuenta: String
    let tokens: [String]
    let carga: Data

    static func leer(_ datos: Data) -> ApnsPedido? {
        guard let json = try? JSONSerialization.jsonObject(with: datos) as? [String: Any],
              json["host"] as? String == anfitrion, json["topic"] as? String == tema,
              let claveId = json["key_id"] as? String, esId(claveId),
              let equipo = json["team_id"] as? String, esId(equipo),
              let servicio = json["service"] as? String, let cuenta = json["account"] as? String,
              let lista = json["tokens"] as? [String], !lista.isEmpty, lista.allSatisfy(esToken),
              let carga = json["payload"] as? [String: Any],
              let bytes = try? JSONSerialization.data(withJSONObject: carga, options: [.sortedKeys]) else { return nil }
        return ApnsPedido(claveId: claveId, equipo: equipo, servicio: servicio, cuenta: cuenta, tokens: lista, carga: bytes)
    }

    static func esId(_ texto: String) -> Bool {
        texto.count == 10 && texto.allSatisfy { $0.isASCII && ($0.isUppercase || $0.isNumber) }
    }

    static func esToken(_ texto: String) -> Bool {
        (64...200).contains(texto.count) && texto.allSatisfy { $0.isHexDigit && !$0.isUppercase }
    }

    /// The one URL a token is sent to.
    func direccion(_ token: String) -> URL? {
        URL(string: "https://\(Self.anfitrion)/3/device/\(token)")
    }
}
