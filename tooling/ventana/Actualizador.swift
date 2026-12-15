// «Buscar versión nueva»: Sparkle 2 inside the bundle (tooling/empaquetar.sh embeds and links it; the project
// install has no Sparkle and compiles this file to nothing). Sparkle only runs when the person asks: the plist
// turns automatic checks, system profile and unattended installs off, and the feed it reads must carry a
// signature from Hunter's own update key (SURequireSignedFeed) over every version it lists, DMG included.
#if canImport(Sparkle)
import AppKit
import Sparkle

final class Actualizador: NSObject, SPUUpdaterDelegate {
    /// One list per chip, served by the public page; a bundle only ever reads its own chip's.
    static let paginaDeListas = "https://deepflowcoder.github.io/hunter/actualizaciones/"
    #if arch(arm64)
    static let chip = "apple-silicon"
    #else
    static let chip = "intel"
    #endif

    /// Channels Sparkle may offer besides the default one (versions with no channel, the stable ones). «Prueba» is the
    /// channel of `<sparkle:channel>prueba</sparkle:channel>` items; with no choice made yet, a test version
    /// (`1.3-prueba.1`) starts in it and any other version in Estable. Never installs anything older: Sparkle only offers newer.
    static func canalesPermitidos(elegido: String, version: String) -> Set<String> {
        switch elegido.trimmingCharacters(in: .whitespacesAndNewlines) {
        case "prueba": return ["prueba"]
        case "estable": return []
        default: return version.contains("-prueba.") ? ["prueba"] : []
        }
    }

    private var controlador: SPUStandardUpdaterController?
    private var updater: SPUUpdater!
    /// What the person chose in Ajustes, read each time Sparkle asks (`servidor --canal`): empty when they have not chosen.
    private let canalElegido: () -> String
    /// Test hook: the version of the update Sparkle found for a probe, or nil when it found none.
    var alSondear: ((String?) -> Void)?
    /// An update was downloaded and extracted but not installed yet: if the person dismisses the dialog there, Sparkle
    /// still installs it when the app quits («Instalar al salir»), so quitting must turn the server off first.
    private(set) var esperaInstalarse = false
    /// Asks the server to turn itself off (`servidor --apagar`) and runs the continuation once it has.
    private let apagarServidor: (@escaping () -> Void) -> Void
    /// Runs before the app quits to be replaced, so the first-Cmd+Q note does not stop the installer.
    private let antesDeReiniciar: () -> Void

    /// `usuario` replaces Sparkle's own dialog with another user driver: the tests answer the dialog's choices through it.
    init(canalElegido: @escaping () -> String, apagarServidor: @escaping (@escaping () -> Void) -> Void, antesDeReiniciar: @escaping () -> Void,
         usuario: SPUUserDriver? = nil) {
        self.canalElegido = canalElegido
        self.apagarServidor = apagarServidor
        self.antesDeReiniciar = antesDeReiniciar
        super.init()
        if let usuario {
            updater = SPUUpdater(hostBundle: .main, applicationBundle: .main, userDriver: usuario, delegate: self)
            try? updater.start()
        } else {
            controlador = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: self, userDriverDelegate: nil)
            updater = controlador?.updater
        }
    }

    /// Whichever way the check starts (the control, the menu, Ajustes' own button) comes here. A press while Sparkle's
    /// dialog is already open only brings it forward: the session's findings must not be forgotten.
    func buscar() {
        if !updater.sessionInProgress { aviso?.empezarBusqueda() }
        updater.checkForUpdates()
    }

    /// Asks the list without showing anything (the tests' way to see what each channel is offered).
    func sondear() { updater.checkForUpdateInformation() }

    func allowedChannels(for updater: SPUUpdater) -> Set<String> {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        return Actualizador.canalesPermitidos(elegido: canalElegido(), version: version)
    }

    /// What the window's title-bar control says (nil in the probe, which has no window).
    var aviso: AvisoDeVersion?

    func updater(_ updater: SPUUpdater, didFindValidUpdate item: SUAppcastItem) {
        aviso?.encontro(OfertaDeVersion(version: item.versionString, mostrada: item.displayVersionString, canal: item.channel ?? ""))
        alSondear?(item.versionString)
    }
    func updaterDidNotFindUpdate(_ updater: SPUUpdater, error: Error) {
        aviso?.sinNovedad()
        alSondear?(nil)
    }

    func updater(_ updater: SPUUpdater, userDidMake choice: SPUUserUpdateChoice, forUpdate item: SUAppcastItem, state: SPUUserUpdateState) {
        switch choice {
        case .skip: aviso?.omitio()
        case .dismiss: aviso?.descarto()
        default: break  // installing: the session goes on and ends in extraction or the relaunch
        }
    }

    /// «No update» also arrives here as an error; any other abort is a check that failed.
    func updater(_ updater: SPUUpdater, didAbortWithError error: Error) {
        let e = error as NSError
        guard e.domain == SUSparkleErrorDomain else { aviso?.fallo(); return }
        switch e.code {
        case Int(SUError.noUpdateError.rawValue): break
        case Int(SUError.installationCanceledError.rawValue): aviso?.descarto()
        default: aviso?.fallo()
        }
    }

    func updater(_ updater: SPUUpdater, didFinishUpdateCycleFor updateCheck: SPUUpdateCheck, error: Error?) { aviso?.terminoCiclo() }

    /// HUNTER_LISTA_URL only changes where the list is read from (tests); a list signed by another key is still refused.
    func feedURLString(for updater: SPUUpdater) -> String? {
        if let otra = ProcessInfo.processInfo.environment["HUNTER_LISTA_URL"], !otra.isEmpty { return otra }
        return Actualizador.paginaDeListas + "lista-" + Actualizador.chip + ".xml"
    }

    func updater(_ updater: SPUUpdater, didExtractUpdate item: SUAppcastItem) {
        esperaInstalarse = true
        aviso?.extrajo(OfertaDeVersion(version: item.versionString, mostrada: item.displayVersionString, canal: item.channel ?? ""))
    }

    /// The server runs code from inside the app that is about to be replaced: it is shut down first, and
    /// Sparkle waits for it before the app quits and the new one opens.
    func updater(_ updater: SPUUpdater, shouldPostponeRelaunchForUpdate item: SUAppcastItem, untilInvokingBlock continuacion: @escaping () -> Void) -> Bool {
        esperaInstalarse = false  // this path shuts the server down itself
        antesDeReiniciar()
        apagarServidor(continuacion)
        return true
    }
}
#endif
