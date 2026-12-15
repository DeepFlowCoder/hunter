// What the window's «Buscar versión nueva» control says: a small state machine fed by the updater's delegate
// (Actualizador.swift) and by the person's clicks. Pure on purpose: it holds no Sparkle type, so the window
// harness drives it without the framework.
import Foundation

/// A version Sparkle offered. `version` is Sparkle's own spelling (`1.5.prueba.1`, what it compares),
/// `mostrada` the one a person reads (`1.5-prueba.1`), `canal` the item's channel, empty for Estable.
struct OfertaDeVersion: Equatable {
    let version: String
    let mostrada: String
    let canal: String

    var esDePrueba: Bool { canal == "prueba" }
}

enum EstadoDeVersion: Equatable {
    case quieto
    case buscando
    /// Found, and the person closed the dialog with «Recordármelo».
    case oferta(OfertaDeVersion)
    /// Downloaded and extracted: Sparkle installs it when Hunter quits.
    case lista(OfertaDeVersion)
    /// The last check failed. Never drawn as «up to date».
    case fallo
}

final class AvisoDeVersion {
    static let clave = "ofertaDeVersion"

    private(set) var estado: EstadoDeVersion = .quieto
    /// Told after every change of `estado`.
    var alCambiar: (() -> Void)?

    private let ajustes: UserDefaults
    private let canalElegido: () -> String
    /// What Sparkle found in the session in progress; it becomes `oferta` only when the person closes the dialog.
    private var candidata: OfertaDeVersion?

    /// `instalada` is Sparkle's spelling of the running version. An offer remembered from an earlier run
    /// shows again at once (no network), unless the running version has caught up with it.
    init(ajustes: UserDefaults, instalada: String, canalElegido: @escaping () -> String) {
        self.ajustes = ajustes
        self.canalElegido = canalElegido
        if let guardada = leer(), AvisoDeVersion.orden(guardada.version, instalada) == .orderedDescending {
            estado = .oferta(guardada)
        } else {
            olvidar()
        }
    }

    // MARK: what the updater tells

    func empezarBusqueda() {
        if case .lista = estado { return }  // the dialog resumes the installation it already holds
        candidata = nil
        poner(.buscando)
    }

    func encontro(_ oferta: OfertaDeVersion) { candidata = oferta }

    /// «Recordármelo», or the dialog closed some other way.
    func descarto() {
        if case .lista = estado { return }
        if let c = candidata { guardar(c); poner(.oferta(c)) } else { poner(.quieto) }
    }

    /// «No instalar esta versión».
    func omitio() {
        if case .lista = estado { return }
        candidata = nil
        olvidar()
        poner(.quieto)
    }

    /// The update Sparkle extracted is the one that installs on quit, whatever was remembered or found before.
    func extrajo(_ oferta: OfertaDeVersion) {
        candidata = oferta
        poner(.lista(oferta))
    }

    func sinNovedad() {
        if case .lista = estado { return }
        candidata = nil
        olvidar()
        poner(.quieto)
    }

    func fallo() {
        if case .lista = estado { return }
        poner(.fallo)
    }

    /// The session ended: whatever is still «buscando» settles on what the session found.
    func terminoCiclo() {
        guard estado == .buscando else { return }
        if let c = candidata { guardar(c); poner(.oferta(c)) } else { poner(.quieto) }
    }

    /// A remembered offer belongs to the channel the person had chosen when it was found.
    func canalCambio(a elegido: String) {
        guard let guardado = ajustes.dictionary(forKey: AvisoDeVersion.clave)?["elegido"] as? String, guardado != elegido else { return }
        olvidar()
        candidata = nil
        if case .oferta = estado { poner(.quieto) }
    }

    // MARK: memory

    private func leer() -> OfertaDeVersion? {
        guard let d = ajustes.dictionary(forKey: AvisoDeVersion.clave) as? [String: String],
              let v = d["version"], !v.isEmpty, let m = d["mostrada"], let c = d["canal"] else { return nil }
        return OfertaDeVersion(version: v, mostrada: m, canal: c)
    }

    private func guardar(_ o: OfertaDeVersion) {
        ajustes.set(["version": o.version, "mostrada": o.mostrada, "canal": o.canal, "elegido": canalElegido()], forKey: AvisoDeVersion.clave)
    }

    private func olvidar() { ajustes.removeObject(forKey: AvisoDeVersion.clave) }

    private func poner(_ nuevo: EstadoDeVersion) {
        guard nuevo != estado else { return }
        estado = nuevo
        alCambiar?()
    }

    /// Versions as Sparkle spells them here: numbers and `prueba` joined by dots. A test version sorts below
    /// the stable one it leads to (`1.5.prueba.1` < `1.5`), as Sparkle's own comparator does.
    static func orden(_ a: String, _ b: String) -> ComparisonResult {
        let x = a.split(separator: ".").map(String.init), y = b.split(separator: ".").map(String.init)
        for i in 0..<max(x.count, y.count) {
            guard i < x.count else { return Int(y[i]) == nil ? .orderedDescending : .orderedAscending }
            guard i < y.count else { return Int(x[i]) == nil ? .orderedAscending : .orderedDescending }
            switch (Int(x[i]), Int(y[i])) {
            case let (m?, n?): if m != n { return m < n ? .orderedAscending : .orderedDescending }
            case (nil, nil): if x[i] != y[i] { return x[i] < y[i] ? .orderedAscending : .orderedDescending }
            case (nil, _): return .orderedAscending
            default: return .orderedDescending
            }
        }
        return .orderedSame
    }
}
