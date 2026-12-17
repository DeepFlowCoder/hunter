// Runs the real Sparkle through Hunter's own Actualizador, with a user driver that answers the dialog by itself (the
// choice is SONDA_ELECCION: dismiss, skip, install, or pausa = a second press while the dialog is open, then dismiss),
// and prints two lines once the window's control would settle: «OFRECE:<versión>» or «OFRECE:nada» for what the list
// offered, and «AVISO:<estado>» for what AvisoDeVersion then says. Runs inside a throwaway app bundle that
// tooling/sonda_publicacion.py builds with the key and the version the case needs (tests/test_canal_sparkle.py: a test
// key; the release check: the real CLAVE_PUBLICA); HUNTER_LISTA_URL says where the list is and SONDA_SERVIDOR is a
// `servidor` stand-in that answers `--canal` from the case's own data folder.
import AppKit
import Sparkle

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let servidor = URL(fileURLWithPath: ProcessInfo.processInfo.environment["SONDA_SERVIDOR"] ?? "/nonexistent")
let eleccion = ProcessInfo.processInfo.environment["SONDA_ELECCION"] ?? "dismiss"

func canal() -> String {
    let p = Process()
    p.executableURL = servidor
    p.arguments = ["--canal"]
    let tubo = Pipe()
    p.standardOutput = tubo
    guard (try? p.run()) != nil else { return "" }
    let salida = String(decoding: tubo.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
    p.waitUntilExit()
    return salida
}

final class Usuario: NSObject, SPUUserDriver {
    var buscarDeNuevo: (() -> Void)?

    func show(_ request: SPUUpdatePermissionRequest, reply: @escaping (SUUpdatePermissionResponse) -> Void) {
        reply(SUUpdatePermissionResponse(automaticUpdateChecks: false, sendSystemProfile: false))
    }
    func showUserInitiatedUpdateCheck(cancellation: @escaping () -> Void) {}
    func showUpdateFound(with appcastItem: SUAppcastItem, state: SPUUserUpdateState, reply: @escaping (SPUUserUpdateChoice) -> Void) {
        switch eleccion {
        case "skip": reply(.skip)
        case "install": reply(.install)
        case "pausa":
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { self.buscarDeNuevo?(); reply(.dismiss) }
        default: reply(.dismiss)
        }
    }
    func showUpdateReleaseNotes(with downloadData: SPUDownloadData) {}
    func showUpdateReleaseNotesFailedToDownloadWithError(_ error: Error) {}
    func showUpdateNotFoundWithError(_ error: Error, acknowledgement: @escaping () -> Void) { acknowledgement() }
    func showUpdaterError(_ error: Error, acknowledgement: @escaping () -> Void) { acknowledgement() }
    func showDownloadInitiated(cancellation: @escaping () -> Void) {}
    func showDownloadDidReceiveExpectedContentLength(_ expectedContentLength: UInt64) {}
    func showDownloadDidReceiveData(ofLength length: UInt64) {}
    func showDownloadDidStartExtractingUpdate() {}
    func showExtractionReceivedProgress(_ progress: Double) {}
    func showReady(toInstallAndRelaunch reply: @escaping (SPUUserUpdateChoice) -> Void) { reply(.dismiss) }
    func showInstallingUpdate(withApplicationTerminated applicationTerminated: Bool, retryTerminatingApplication: @escaping () -> Void) {}
    func showUpdateInstalledAndRelaunched(_ relaunched: Bool, acknowledgement: @escaping () -> Void) { acknowledgement() }
    func dismissUpdateInstallation() {}
}

let usuario = Usuario()
let actualizador = Actualizador(canalElegido: canal, apagarServidor: { $0() }, antesDeReiniciar: {}, usuario: usuario)
// The bundle's own defaults domain: the test removes it with the bundle id, so nothing is left in the person's preferences.
let aviso = AvisoDeVersion(ajustes: .standard, instalada: "0", canalElegido: canal)
actualizador.aviso = aviso
usuario.buscarDeNuevo = { actualizador.buscar() }
var ofrecido = "nada"
actualizador.alSondear = { version in ofrecido = version ?? "nada" }
aviso.alCambiar = {
    let texto: String
    switch aviso.estado {
    case .buscando: return
    case .quieto: texto = "quieto"
    case .fallo: texto = "fallo"
    case .oferta(let o): texto = "oferta:\(o.mostrada)|\(o.canal)"
    case .lista(let o): texto = "lista:\(o.mostrada)|\(o.canal)"
    }
    print("OFRECE:\(ofrecido)")
    print("AVISO:\(texto)")
    fflush(stdout)
    exit(0)
}
actualizador.buscar()
DispatchQueue.main.asyncAfter(deadline: .now() + 25) { print("SIN RESPUESTA"); exit(2) }
app.run()
