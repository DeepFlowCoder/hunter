// Hunter's own window: the same pages the server already serves, in the WebKit of the Mac.
// The window only shows Hunter: it runs `servidor` (the same `app.sh abrir` as ever, which starts
// the server or reuses the one already up) to get the entry link, and then leaves the server alone.
// Closing the window or quitting never stops it; the page's Apagar does. The exception is an update: «Instalar y
// reiniciar», and a Cmd+Q while a downloaded update waits to install on quit (applicationShouldTerminate), stop it
// first (apagarElServidor), because the app being replaced must not have a server running from it.
// While the server has no page yet (opening), could not start (failure) or was turned off with
// Apagar, the same window draws its own state page (Estados.swift) with the way forward.
import AppKit
import UserNotifications
import WebKit

/// Which file the save panel's replace alert covered. AppKit asks `userEnteredFilename` when the
/// person presses Save, before it shows that alert, and `validate` after it: a file that differs
/// between the two reads was never shown to the person, so `visto` stays nil and nothing is replaced.
/// If the first read never happens, nothing is vouched for either.
final class Confirmacion: NSObject, NSOpenSavePanelDelegate {
    var visto: String?
    private var antes: [String: String?] = [:]
    func panel(_ sender: Any, userEnteredFilename filename: String, confirmed okFlag: Bool) -> String? {
        if okFlag, let dir = (sender as? NSSavePanel)?.directoryURL {
            antes[dir.appendingPathComponent(filename).path] = Ventana.identidad(dir.appendingPathComponent(filename))
        }
        return filename
    }
    func panel(_ sender: Any, validate url: URL) throws {
        let ahora = Ventana.identidad(url)
        if let previa = antes[url.path], previa == ahora { visto = ahora } else { visto = nil }
    }
}

/// The window's top 28 px, where the hidden title bar would stand: the page runs under it to the window's top edge,
/// so the person still drags the window from this strip. Outside the strip, clicks reach the web view beneath.
final class BarraDeArrastre: NSView {
    static let alto: CGFloat = 28
    override var isOpaque: Bool { false }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }
}

final class Ventana: NSObject, NSApplicationDelegate, NSWindowDelegate, NSToolbarDelegate, NSMenuItemValidation, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler, UNUserNotificationCenterDelegate {
    let servidor: URL
    let plazoEntrada: TimeInterval
    var window: NSWindow!
    var web: WKWebView!
    var inicio: URL?
    var cola: [String] = []
    var pendiente = ""
    var fallado = false
    /// Each start (the first, Reintentar, Encender de nuevo) is one attempt; what an earlier attempt's launcher
    /// still prints or its deadline firing late must not touch the current one.
    var intento = 0
    var apagado = false
    /// Name of the state page on screen (Estado.nombre), nil while a Hunter page is.
    var mostrando: String?
    /// When the first state page was handed to the web view, and when it finished loading; the opening
    /// test measures wall time from the end of launch and the CPU the process spent between the end of launch and asking.
    var lanzado: Date?
    var primerPedido: Date?
    var cpuAlLanzar: Double?
    var cpuAlPedir: Double?
    var primerPintado: Date?
    var rutaRegistro: String?
    /// A form of Ajustes to submit once that page has loaded (Buscar versión nueva, Apagar): the page's own button's route.
    var enviarAlCargar: String?
    /// Where to go once the first page has loaded: a tapped daily notice that launched the app.
    var irAlCargar: String?
    var salidaAvisada = false
    /// Opens Sparkle's dialog when the bundle carries it (`activarActualizaciones`); nil in the project install,
    /// where «Buscar versión nueva» keeps asking the server as it always did.
    var buscarActualizacion: (() -> Void)?
    var ultimaBusqueda = ""
    /// The title bar's update control and what it says; both nil where the bundle has no Sparkle (ControlDeVersion.swift).
    var aviso: AvisoDeVersion?
    var itemDeVersion: ItemDeVersion?
    var itemDeTitulo: NSToolbarItem?
    var botonDeVersion: BotonDeVersion?
    var instaladaMostrada = ""
    var firmaDeVersion = ""
    var leerCanal: (() -> String)?
    var senales: [DispatchSourceSignal] = []
    var botonAtras: NSToolbarItem?
    var botonAdelante: NSToolbarItem?
    var observadores: [NSKeyValueObservation] = []
    var descargas: [ObjectIdentifier: (temporal: URL, destino: URL, autorizado: String?)] = [:]
    /// What the launcher handed over with the entry link (`&v=`) for the form windows' own door; never logged or shown.
    var servidorDeFormularios: ServidorDeVentana?
    var formularios: [VentanaFormulario] = []
    /// Roles whose form window was asked of the server and has not opened yet.
    var formulariosPedidos: Set<String> = []
    /// «Adelantar sin ti hasta Revisión»: the role a window behind the person's is working on, one at a time ("" while the
    /// server is asked which); the next opens once it tells how far it got, fails to open or closes.
    var adelantando: String?

    // What touches the person's Mac outside this window. The app uses the defaults;
    // tests/ventana_harness replaces them to observe the same code without panels or a browser.
    var abrirExterno: (URL) -> Void = { NSWorkspace.shared.open($0) }
    /// «Conectar Gmail»: Google's sign-in in macOS's own sign-in window (AccesoDeGoogle.swift), never a browser tab;
    /// the second argument is told why that window could not open.
    lazy var iniciarAccesoDeGoogle: (URL, @escaping (String) -> Void) -> Void = { [unowned self] url, fallo in
        self.accesoDeGoogle.empezar(url, sobre: self.window, fallo: fallo)
    }
    let accesoDeGoogle = AccesoDeGoogle()
    /// Hunter in front of the person's other apps: what they type goes to this window from then on.
    var traerAlFrente: () -> Void = { NSApp.activate(ignoringOtherApps: true) }
    /// The chosen file and which file (see `identidad`) was at it when the panel confirmed: replacing
    /// is allowed only for that one. The default reads it inside the panel's own validation step.
    var elegirDestino: (String) -> (url: URL, visto: String?)? = { nombre in
        let p = NSSavePanel()
        p.nameFieldStringValue = nombre
        let confirmacion = Confirmacion()
        p.delegate = confirmacion
        guard p.runModal() == .OK, let u = p.url else { return nil }
        return (u, confirmacion.visto)
    }
    /// «Exportar mis datos» saves a .zip of the person's whole search: a folder that iCloud syncs would send it to the cloud.
    /// The rule is instalar-icono.sh's (the folder, or one above it, belongs to the CloudDocs file-provider domain) plus ~/Library/Mobile Documents by path.
    var enICloud: (URL) -> Bool = { Ventana.carpetaEnICloud($0) }
    /// True when the person chooses another folder (the default button); false keeps this one.
    var elegirOtraCarpeta: (URL) -> Bool = { carpeta in
        let a = NSAlert()
        a.messageText = "Esa carpeta se sube a iCloud"
        a.informativeText = "Tus datos de búsqueda saldrían de tu Mac. ¿Guardas el .zip en otra carpeta?"
        a.addButton(withTitle: "Elegir otra carpeta"); a.addButton(withTitle: "Guardar aquí")
        return a.runModal() == .alertFirstButtonReturn
    }
    var elegirArchivos: (WKOpenPanelParameters) -> [URL]? = { o in
        let p = NSOpenPanel()
        p.allowsMultipleSelection = o.allowsMultipleSelection
        p.canChooseDirectories = o.allowsDirectories
        return p.runModal() == .OK ? p.urls : nil
    }
    /// «Llenar en Hunter»: where the form windows keep the person's company sign-ins (WebKit's own store, on this Mac only,
    /// outside Hunter's data folder and so outside Tus datos), where they open, and the rule for their addresses.
    var almacenDeFormularios: WKWebsiteDataStore = .default()
    var colocarFormulario: (NSWindow) -> Void = { $0.center() }
    /// The page a form window loads for the address Hunter's server gave; the app loads it as given.
    var urlDelFormulario: (URL) -> URL = { $0 }
    var configurarFormulario: (VentanaFormulario) -> Void = { _ in }
    /// Told of each failure the window shows (tests record it); the window itself always shows it.
    var alFallar: ((String) -> Void)?
    /// What the person's Mac keeps between runs: text size and whether the Cmd+Q note was read.
    var ajustes = UserDefaults.standard
    var abrirArchivo: (URL) -> Void = { NSWorkspace.shared.open($0) }
    var mostrarAcerca: () -> Void = {
        NSApp.orderFrontStandardAboutPanel(options: [.applicationName: "Hunter"])
        NSApp.activate(ignoringOtherApps: true)
    }
    var pedirBusqueda: (String) -> String? = { previa in
        let campo = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        campo.stringValue = previa
        let a = NSAlert()
        a.messageText = "Buscar en la página"
        a.accessoryView = campo
        a.addButton(withTitle: "Buscar"); a.addButton(withTitle: "Cancelar")
        a.window.initialFirstResponder = campo
        return a.runModal() == .alertFirstButtonReturn ? campo.stringValue : nil
    }
    var confirmarApagar: () -> Bool = {
        let a = NSAlert()
        a.messageText = "¿Apagar Hunter?"
        a.informativeText = "La búsqueda, el teléfono y la extensión dejarán de funcionar hasta que lo vuelvas a encender."
        a.addButton(withTitle: "Apagar Hunter"); a.addButton(withTitle: "Cancelar")
        return a.runModal() == .alertFirstButtonReturn
    }
    /// The one note of the first Cmd+Q: Hunter stays on, and where it is turned off.
    var notaDeSalida: (String) -> Void = { texto in
        let a = NSAlert()
        a.messageText = "Hunter sigue encendido"
        a.informativeText = texto
        a.addButton(withTitle: "Entendido")
        a.runModal()
    }
    static let textoDeSalida = "Salir cierra la ventana, pero Hunter sigue funcionando: la búsqueda, el teléfono y la extensión siguen activos. "
        + "Para apagarlo, usa Hunter ▸ Apagar Hunter, o el botón Apagar de Ajustes."
    static let guia = "https://github.com/DeepFlowCoder/hunter#readme"
    /// Runs right after a replacement freed the temporary name (the window of the race the recovery
    /// guards); tests use it to put a foreign file there.
    var trasReemplazar: (URL) -> Void = { _ in }
    /// Runs once our copy has stepped aside and before the displaced file is put back: the window of
    /// the race in which another program can take the final name.
    var trasApartar: (URL) -> Void = { _ in }
    lazy var avisar: (String) -> Void = { [unowned self] texto in
        let a = NSAlert(); a.messageText = "Hunter"; a.informativeText = texto; a.addButton(withTitle: "Aceptar")
        a.beginSheetModal(for: self.window, completionHandler: nil)
    }

    // `plazoEntrada`: the server's own wait for the entry link is 10 s (app.sh); a first start
    // of a fresh bundle can take longer, so the window gives it 30 s before saying so.
    init(servidor: URL, plazoEntrada: TimeInterval = 30) {
        self.servidor = servidor
        self.plazoEntrada = plazoEntrada
        // AppKit adds Dictation, Emoji and tab items of its own to the menus; the bar has the commands it declares.
        UserDefaults.standard.set(true, forKey: "NSDisabledDictationMenuItem")
        UserDefaults.standard.set(true, forKey: "NSDisabledCharacterPaletteMenuItem")
        NSWindow.allowsAutomaticWindowTabbing = false
    }

    // MARK: arranque

    static let minimo = NSSize(width: 480, height: 600)

    func applicationDidFinishLaunching(_ n: Notification) {
        lanzado = Date()
        cpuAlLanzar = Double(clock()) / Double(CLOCKS_PER_SEC)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "Hunter"  // kept for the Window menu and Mission Control; the title bar itself is hidden
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.backgroundColor = Pantalla.fondo
        window.contentMinSize = Ventana.minimo
        // Closing only hides the window: Hunter stays in the Dock and the server keeps running.
        window.isReleasedWhenClosed = false
        flechas()
        window.center()
        window.setFrameAutosaveName("Hunter")
        respetarMinimo()
        window.makeKeyAndOrderFront(nil)
        traerAlFrente()
        // Only an app inside a bundle has a notification center; the delegate also receives the tap that launched it.
        if Bundle.main.bundleIdentifier != nil { UNUserNotificationCenter.current().delegate = self }
        activarActualizaciones()
        empezar()
        // After the first page is requested: building 34 commands is the slowest part of launching.
        NSApp.mainMenu = menu()
        for s in [SIGTERM, SIGINT] {
            signal(s, SIG_IGN)
            let fuente = DispatchSource.makeSignalSource(signal: s, queue: .main)
            fuente.setEventHandler { [weak self] in self?.salidaAvisada = true; NSApp.terminate(nil) }
            fuente.resume()
            senales.append(fuente)
        }
    }

    /// `contentMinSize` limits the person's dragging; a frame saved by an older version, or on a smaller
    /// screen, comes back through `setFrame`, which does not check it.
    func respetarMinimo() {
        let contenido = window.contentRect(forFrameRect: window.frame).size
        if contenido.width < Ventana.minimo.width || contenido.height < Ventana.minimo.height {
            window.setContentSize(NSSize(width: max(contenido.width, Ventana.minimo.width),
                                         height: max(contenido.height, Ventana.minimo.height)))
        }
    }

    /// Opening, and again for Reintentar and Encender de nuevo: the state page first, then the launcher.
    func empezar() {
        intento += 1
        let este = intento
        inicio = nil
        pintarControlDeVersion()
        fallado = false
        apagado = false
        cola = []
        pendiente = ""
        mostrar(.abriendo)
        arrancar(este)
        DispatchQueue.main.asyncAfter(deadline: .now() + plazoEntrada) { [weak self] in
            guard let s = self, s.intento == este, s.inicio == nil else { return }
            s.fallo("Hunter tardó demasiado en abrir.\n\n" + s.cola.joined(separator: "\n"))
        }
    }

    /// Every web view of the window shares it, so the state pages' message handler is registered once.
    lazy var configuracion: WKWebViewConfiguration = {
        let c = WKWebViewConfiguration()
        c.userContentController.add(self, name: "hunter")
        c.userContentController.add(self, name: "llenar")
        c.userContentController.add(self, name: "portales")
        c.userContentController.addScriptMessageHandler(ListaDeMisPortales(self), contentWorld: .page, name: "portalesLista")
        // The page pads its sidebar under the traffic lights (`html.ventana` in ui_base.CSS); the browser and the
        // phone never load this script.
        c.userContentController.addUserScript(WKUserScript(source: "document.documentElement.classList.add('ventana')",
                                                           injectionTime: .atDocumentStart, forMainFrameOnly: true))
        // Hunter's server reads it on «Conectar Gmail» (sources_ui.WINDOW_AGENT): this window runs that sign-in itself.
        // Only Hunter's pages load here; the form windows keep their own configuration.
        c.applicationNameForUserAgent = "HunterVentana"
        return c
    }()

    /// A state page is put in a new web view, so nothing is behind it. WebKit keeps no history item for a page given
    /// as text (loadHTMLString): in the same view the earlier pages stayed in its history, and Back, ⌘[, Delete or
    /// the swipe showed WebKit's copy of a page whose server may no longer answer (after Apagar it never does). The
    /// next start's pages load in this view too, so they never lead back to the server that was turned off either.
    /// The replaced view stops reporting to the window: a late failure of its loads is not this start's.
    func nuevaVista() {
        if let vieja = web { vieja.navigationDelegate = nil; vieja.uiDelegate = nil }
        web = WKWebView(frame: .zero, configuration: configuracion)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.underPageBackgroundColor = Pantalla.fondo
        let guardado = CGFloat(ajustes.double(forKey: "zoom"))
        if guardado >= Ventana.pasos.first!, guardado <= Ventana.pasos.last! { web.pageZoom = guardado }
        // The page extends under the transparent title bar; a transparent strip over its top 28 px drags the
        // window and passes every other click to the web view.
        let contenedor = NSView(frame: NSRect(origin: .zero, size: window.contentRect(forFrameRect: window.frame).size))
        contenedor.autoresizingMask = [.width, .height]
        window.contentView = contenedor
        web.frame = contenedor.bounds
        web.autoresizingMask = [.width, .height]
        contenedor.addSubview(web)
        let arrastre = BarraDeArrastre(frame: NSRect(x: 0, y: contenedor.bounds.height - BarraDeArrastre.alto,
                                                     width: contenedor.bounds.width, height: BarraDeArrastre.alto))
        arrastre.identifier = NSUserInterfaceItemIdentifier("arrastre")
        arrastre.autoresizingMask = [.width, .minYMargin]
        contenedor.addSubview(arrastre)
        window.makeFirstResponder(web)
        observadores = [
            web.observe(\.canGoBack, options: [.initial, .new]) { [weak self] w, _ in self?.botonAtras?.isEnabled = w.canGoBack },
            web.observe(\.canGoForward, options: [.initial, .new]) { [weak self] w, _ in self?.botonAdelante?.isEnabled = w.canGoForward },
        ]
    }

    func mostrar(_ estado: Estado) {
        nuevaVista()
        mostrando = estado.nombre
        pintarControlDeVersion()
        if primerPedido == nil { primerPedido = Date(); cpuAlPedir = Double(clock()) / Double(CLOCKS_PER_SEC) }
        web.loadHTMLString(Pantalla.html(estado), baseURL: nil)
    }

    // MARK: lo que dicen las pantallas de estado

    /// Only the state pages talk to the window; a Hunter page (http) reaches `llenar`, and Mis datos' own page `portales` (its origin and path are checked there), nothing else.
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        if m.name == "llenar" { llenarEnHunter(m); return }
        if m.name == "portales" { portales(m); return }
        guard mostrando != nil, m.frameInfo.isMainFrame, m.frameInfo.request.url?.scheme == "about" || m.frameInfo.request.url == nil,
              let accion = m.body as? String else { return }
        switch accion {
        case "reintentar": empezar()
        case "registro": verRegistro()
        default: break
        }
    }

    // MARK: Llenar en Hunter

    /// A Hunter page's button asks for it by role key and the one-use visit token Hunter's server gave that press: the server
    /// decides the address, the pass and the scripts, so a page can never name a place to open. Only the main frame of a Hunter page of this window may ask.
    func llenarEnHunter(_ m: WKScriptMessage) {
        guard mostrando == nil, m.frameInfo.isMainFrame, m.webView === web, let base = inicio,
              let pagina = m.frameInfo.request.url, Destino.para(pagina, inicio: base) == .dentro,
              let cuerpo = m.body as? [String: Any] else { return }
        // The walk asks for the run it keeps on Hunter's server: the page names no role, the server says which is next.
        if cuerpo["adelantar"] as? Bool == true { adelantar(); return }
        guard let clave = cuerpo["clave"] as? String else { return }
        abrirFormulario(clave: clave, visita: cuerpo["visita"] as? String ?? "")
    }

    /// Opens the next role of «Adelantar sin ti hasta Revisión», unless a window is already working ahead.
    func adelantar() {
        guard adelantando == nil, mostrando == nil, let servidor = servidorDeFormularios else { return }
        adelantando = ""
        servidor.pedir("/llenar/ventana/adelanto", ["paso": "siguiente"]) { [self] estado, json in
            guard estado == 200, let clave = json["key"] as? String, !clave.isEmpty else { adelantando = nil; return }
            adelantando = clave
            abrirFormulario(clave: clave, adelante: true)
        }
    }

    /// The window working ahead on `clave` is done with Hunter for now: the next role opens.
    func adelantoTermino(_ clave: String) {
        guard adelantando == clave else { return }
        adelantando = nil
        adelantar()
    }

    /// A role of the run that gets no window of its own: the server is told why, then the next one opens.
    private func saltarAdelanto(_ clave: String, _ estado: String) {
        guard let servidor = servidorDeFormularios else { adelantoTermino(clave); return }
        servidor.pedir("/llenar/ventana/adelanto", ["paso": "estado", "key": clave, "estado": estado]) { [self] _, _ in adelantoTermino(clave) }
    }

    /// `adelante`: for «Adelantar», behind the person's windows; a failure shows nothing and the run goes on.
    func abrirFormulario(clave: String, visita: String = "", adelante: Bool = false) {
        // One window per role: a second press brings the open one forward and fills nothing again. A press while the first
        // one is still being asked of Hunter's server counts as open too. A role the person already has open is theirs.
        if let abierta = formularios.first(where: { $0.clave == clave }) {
            if adelante { saltarAdelanto(clave, "tuya") } else { abierta.traerAlFrente(traerAlFrente) }
            return
        }
        guard !formulariosPedidos.contains(clave) else { if adelante { saltarAdelanto(clave, "tuya") }; return }
        guard let servidor = servidorDeFormularios else {
            if !adelante { avisar("Esta ventana no tiene permiso para llenar formularios. Cierra Hunter y ábrelo de nuevo con su icono.") }
            return
        }
        formulariosPedidos.insert(clave)
        servidor.pedir("/llenar/ventana/abrir", ["key": clave, "visita": visita, "adelanto": adelante]) { [self] estado, json in
            formulariosPedidos.remove(clave)
            guard estado == 200, let texto = json["url"] as? String, let url = URL(string: texto),
                  let scripts = json["scripts"] as? [String] else {
                if adelante { saltarAdelanto(clave, "no_abrio") } else { avisar((json["error"] as? String) ?? "Hunter no pudo abrir el formulario.") }
                return
            }
            let titulo = [json["company"], json["title"]].compactMap { $0 as? String }.filter { !$0.isEmpty }.joined(separator: " · ")
            let f = VentanaFormulario(servidor: servidor, clave: clave, titulo: titulo.isEmpty ? "Hunter" : "Hunter · " + titulo,
                                      scripts: scripts, almacen: almacenDeFormularios, adelantada: adelante)
            f.abrirExterno = abrirExterno
            f.avisar = { [weak self] in self?.avisar($0) }
            f.alAdelantar = { [weak self] en in self?.adelantoTermino(en.clave) }
            f.alCerrar = { [weak self] cerrada in
                self?.formularios.removeAll { $0 === cerrada }
                // A window that worked ahead and was never in front held nothing the person could have sent.
                if cerrada.mostrada { self?.preguntarSiLaEnviaste(clave) }
                if cerrada.adelantada { self?.adelantoTermino(clave) }
            }
            configurarFormulario(f)
            formularios.append(f)
            if adelante {
                f.abrirDetras(urlDelFormulario(url), colocar: colocarFormulario)
            } else {
                f.abrir(urlDelFormulario(url), colocar: colocarFormulario, traerAlFrente: traerAlFrente)
            }
        }
    }

    /// Closing a form window shows the role's «¿La enviaste?» step; it changes no stage, the person answers there. A page
    /// of this window holding text the person typed and has not saved stays as it is.
    func preguntarSiLaEnviaste(_ clave: String) {
        guard mostrando == nil, let base = inicio, var partes = URLComponents(url: base, resolvingAgainstBaseURL: false) else { return }
        partes.path = "/vacante"
        partes.queryItems = [URLQueryItem(name: "k", value: clave), URLQueryItem(name: "paso", value: "3")]
        guard let url = partes.url else { return }
        let escrito = "[...document.querySelectorAll('input:not([type=hidden]):not([type=file]), textarea, select')].some(e => e.tagName === 'SELECT' ? [...e.options].some(o => o.selected !== o.defaultSelected) : /^(checkbox|radio)$/.test(e.type) ? e.checked !== e.defaultChecked : e.value !== e.defaultValue)"
        web.evaluateJavaScript(escrito) { [weak self] resultado, _ in
            // Only a clean «nothing typed» answer reloads; a failed read leaves the page alone.
            if (resultado as? Bool) == false { self?.web.load(URLRequest(url: url)) }
        }
    }

    /// The launcher prints the log's path when it fails; otherwise it is asked for it (`servidor --log`).
    func rutaDelRegistro() -> String? {
        if let r = rutaRegistro { return r }
        let p = Process()
        p.executableURL = servidor
        p.arguments = ["--log"]
        let tubo = Pipe()
        p.standardOutput = tubo
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return nil }
        let salida = String(decoding: tubo.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        p.waitUntilExit()
        let ruta = salida.split(separator: "\n").first.map(String.init)
        rutaRegistro = ruta
        return ruta
    }

    @objc func verRegistro() {
        if let ruta = rutaDelRegistro(), FileManager.default.fileExists(atPath: ruta) {
            abrirArchivo(URL(fileURLWithPath: ruta))
        } else {
            avisar("Todavía no hay registro: Hunter no ha escrito nada en esta Mac.")
        }
    }

    /// Back and Forward live in the title bar, with no address bar or tabs. WebKit owns the history:
    /// the buttons only mirror `canGoBack`/`canGoForward`, so they go dim when there is nowhere to go.
    func flechas() {
        func boton(_ id: String, _ simbolo: String, _ ayuda: String, _ accion: Selector) -> NSToolbarItem {
            let i = NSToolbarItem(itemIdentifier: NSToolbarItem.Identifier(id))
            i.image = NSImage(systemSymbolName: simbolo, accessibilityDescription: ayuda)
            i.label = ayuda
            i.toolTip = ayuda
            i.target = self
            i.action = accion
            i.isNavigational = true  // system back/forward placement: before the title, like Safari and Finder
            i.autovalidates = false  // otherwise the toolbar re-enables an item that has a target and action
            i.isEnabled = false
            return i
        }
        botonAtras = boton("atras", "chevron.left", "Atrás", #selector(atras))
        botonAdelante = boton("adelante", "chevron.right", "Adelante", #selector(adelante))
        ayudas()
        let barra = NSToolbar(identifier: "navegacion")
        barra.delegate = self
        barra.displayMode = .iconOnly
        barra.allowsUserCustomization = false
        window.toolbar = barra
        // The menu's key is localized after launch and the menu announces the change, even if the window never becomes key.
        NotificationCenter.default.addObserver(self, selector: #selector(menuCambio), name: NSMenu.didChangeItemNotification, object: nil)
        window.toolbarStyle = .unifiedCompact
    }
    /// AppKit localizes the menu's keys after launch, so the hints are read again whenever a menu item changes
    /// (`menuCambio`), not just once at launch.
    func ayudas() {
        for (i, nombre, accion) in [(botonAtras, "Atrás", #selector(atras)), (botonAdelante, "Adelante", #selector(adelante))] {
            i?.toolTip = nombre + atajo(accion)
        }
    }
    @objc func menuCambio(_ n: Notification) { ayudas() }
    /// « (⌘x)» as the Ver menu shows it: AppKit localizes a key the layout cannot type directly
    /// (on a Latin American keyboard ⌘[ reads ⌘{), so the hint copies the item instead of assuming the key.
    func atajo(_ accion: Selector) -> String {
        guard let item = NSApp.mainMenu?.items.flatMap({ $0.submenu?.items ?? [] }).first(where: { $0.action == accion }),
              !item.keyEquivalent.isEmpty else { return "" }
        return " (⌘" + item.keyEquivalent.uppercased() + ")"
    }
    func toolbarDefaultItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] { [.init("atras"), .init("adelante")] }
    func toolbarAllowedItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] { toolbarDefaultItemIdentifiers(t) + [.init(Ventana.identificadorDeTitulo), .init(Ventana.identificadorDeVersion)] }
    func toolbar(_ t: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier, willBeInsertedIntoToolbar: Bool) -> NSToolbarItem? {
        id.rawValue == "atras" ? botonAtras : id.rawValue == "adelante" ? botonAdelante : id.rawValue == Ventana.identificadorDeVersion ? itemDeVersion : id.rawValue == Ventana.identificadorDeTitulo ? itemDeTitulo : nil
    }
    @objc func atras() { web.goBack() }
    @objc func adelante() { web.goForward() }
    @objc func recargar() { web.reload() }

    // MARK: el servidor

    func arrancar(_ este: Int) {
        let p = Process()
        p.executableURL = servidor
        let tubo = Pipe()
        p.standardOutput = tubo
        p.standardError = tubo
        do { try p.run() } catch {
            fallo("No pude abrir el programa que enciende Hunter:\n\(servidor.path)\n\n\(error.localizedDescription)")
            return
        }
        // One reader to the end of the pipe: lines can never be split between two consumers,
        // and the end of the output is when the launcher (and any server it started) is gone.
        let lector = tubo.fileHandleForReading
        Thread.detachNewThread { [weak self] in
            while true {
                let datos = lector.availableData
                if datos.isEmpty { break }
                DispatchQueue.main.async { if self?.intento == este { self?.leer(datos) } }
            }
            DispatchQueue.main.async { if self?.intento == este { self?.finDeSalida() } }
        }
    }

    func leer(_ datos: Data) {
        pendiente += String(decoding: datos, as: UTF8.self)
        while let corte = pendiente.firstIndex(of: "\n") {
            linea(String(pendiente[..<corte]))
            pendiente = String(pendiente[pendiente.index(after: corte)...])
        }
    }

    func linea(_ l: String) {
        // The entry link is single use and only this window may see it: it is never kept in `cola`.
        if inicio == nil, l.hasPrefix("http://127.0.0.1:"), l.contains("/entrar?t="), let enlace = URL(string: l) {
            // `&v=` is the credential of the form windows: it stays here and the page is loaded without it.
            var partes = URLComponents(url: enlace, resolvingAgainstBaseURL: false)!
            let clave = partes.queryItems?.first { $0.name == "v" }?.value
            partes.queryItems = partes.queryItems?.filter { $0.name != "v" }
            let u = partes.url ?? enlace
            inicio = u
            servidorDeFormularios = clave.flatMap { c in URL(string: "/", relativeTo: u).map { ServidorDeVentana(base: $0.absoluteURL, clave: c) } }
            pintarControlDeVersion()
            web.load(URLRequest(url: u))
            mostrando = nil
            return
        }
        let prefijo = "El detalle está en: "
        if l.hasPrefix(prefijo) { rutaRegistro = String(l.dropFirst(prefijo.count)) }
        cola.append(Destino.sinEnlaceDeEntrada(l))
        if cola.count > 8 { cola.removeFirst() }
    }

    func finDeSalida() {
        if !pendiente.isEmpty { linea(pendiente); pendiente = "" }
        if inicio == nil {
            fallo("No se pudo abrir Hunter.\n\n" + cola.joined(separator: "\n"))
        }
    }

    func fallo(_ texto: String) {
        guard !fallado else { return }
        fallado = true
        alFallar?(texto)
        mostrar(.fallo(texto))
    }

    /// First Cmd+Q only: Hunter keeps running, and the person is told where it is turned off.
    /// A signal (a stop request from outside) quits without it. The one exception to «Cmd+Q never turns Hunter off»:
    /// an update already extracted will be installed by Sparkle on quit, and the app it replaces must not have a
    /// server running from it, so the server is shut down first and the quit waits for that.
    /// Every quit from a Hunter page first waits for the decisions the page still holds (`deliverWaitingDecisions`).
    func applicationShouldTerminate(_ s: NSApplication) -> NSApplication.TerminateReply {
        #if canImport(Sparkle)
        if actualizador?.esperaInstalarse == true {
            salidaAvisada = true
            apagarElServidor { NSApp.reply(toApplicationShouldTerminate: true) }
            return .terminateLater
        }
        #endif
        if !salidaAvisada, inicio != nil, !apagado, !ajustes.bool(forKey: "avisoDeSalida") {
            ajustes.set(true, forKey: "avisoDeSalida")
            notaDeSalida(Ventana.textoDeSalida)
        }
        guard showsHunterPage else { return .terminateNow }
        deliverWaitingDecisions { NSApp.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    var showsHunterPage: Bool { mostrando == nil && inicio != nil && !apagado }
    /// How long a quit waits for the server's answer: a page or server that does not answer delays it this much at most.
    static let deliveryDeadline: TimeInterval = 5

    /// Nuevas' deck, Todas' case and the role page (Vacante) hold each decision 8 s before they send it, and send
    /// what waits as their page goes away. A quit takes no page away, and what the app still has on its way ends with
    /// it, so before the app quits or stops the server the page is asked to send its waiting decisions now
    /// (`hunterBeforeQuit`), and `done` runs once the server has answered. Any other page answers at once; without a
    /// Hunter page `done` runs at once.
    func deliverWaitingDecisions(_ done: @escaping () -> Void) {
        guard showsHunterPage else { done(); return }
        var waiting = true
        let finish = { if waiting { waiting = false; done() } }
        web.callAsyncJavaScript("await window.hunterBeforeQuit?.()", arguments: [:], in: nil, in: .page) { _ in finish() }
        // A run-loop timer, never `DispatchQueue.main`, for the reason given in `apagarElServidor`.
        RunLoop.main.add(Timer(timeInterval: Ventana.deliveryDeadline, repeats: false) { _ in finish() }, forMode: .common)
    }

    func applicationWillTerminate(_ n: Notification) {
        for (_, d) in descargas { try? FileManager.default.removeItem(at: d.temporal) }  // no partial file stays beside the destination
        descargas.removeAll()
        for f in formularios { f.borrarCopias() }  // a quit closes no window, so no copy of a CV is left for windowWillClose
    }

    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows v: Bool) -> Bool {
        if !v { window.makeKeyAndOrderFront(nil) }
        return true
    }

    // MARK: actualizaciones

    #if canImport(Sparkle)
    var actualizador: Actualizador?
    func activarActualizaciones() {
        let a = Actualizador(canalElegido: { [weak self] in self?.canalDeVersiones() ?? "" },
                             apagarServidor: { [weak self] listo in self?.apagarElServidor(listo) },
                             antesDeReiniciar: { [weak self] in self?.salidaAvisada = true })
        actualizador = a
        buscarActualizacion = { a.buscar() }
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        instalarControlDeVersion(instalada: version, canal: { [weak self] in self?.canalDeVersiones() ?? "" })
        a.aviso = aviso
    }
    #else
    func activarActualizaciones() {}
    #endif

    /// The channel the person picked in Ajustes, asked of the launcher (`servidor --canal`); empty when none.
    func canalDeVersiones() -> String {
        let p = Process()
        p.executableURL = servidor
        p.arguments = ["--canal"]
        let tubo = Pipe()
        p.standardOutput = tubo
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return "" }
        let salida = String(decoding: tubo.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        p.waitUntilExit()
        return salida
    }

    /// `servidor --apagar` is `app.sh cerrar`, the terminal's way to stop the server (the page's Apagar ends in the
    /// server's own shutdown_soon instead). Whatever the answer, the
    /// update goes on only after it returns, because the replaced app must not have a server running from it.
    /// The decisions the page still holds reach the server first: once it is stopped nothing can record them.
    func apagarElServidor(_ listo: @escaping () -> Void) {
        deliverWaitingDecisions { [self] in
            let p = Process()
            p.executableURL = servidor
            p.arguments = ["--apagar"]
            p.standardOutput = FileHandle.nullDevice
            p.standardError = FileHandle.nullDevice
            // A quit asked from inside a main-queue block (the SIGTERM/SIGINT source on `.main`) waits in `.terminateLater`
            // in a nested loop that cannot drain the main queue again until that block returns, so a plain
            // `DispatchQueue.main.async` reply would never run and the app would never quit; a run-loop block does run.
            p.terminationHandler = { _ in
                RunLoop.main.perform(inModes: [.default, .modalPanel, .eventTracking]) { listo() }
                CFRunLoopWakeUp(CFRunLoopGetMain())
            }
            do { try p.run() } catch { listo() }
        }
    }

    // MARK: navegación propia

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if mostrando != nil, primerPintado == nil { primerPintado = Date() }
        pintarControlDeVersion()  // a page is on screen now, or a state page: the control follows the menu command
        guard mostrando == nil, let u = w.url, let base = inicio, Destino.para(u, inicio: base) == .dentro else { return }
        if u.path == "/ajustes" { revisarCanalDeVersion() }
        if u.path == "/apagar" {
            // Apagar's page loaded: the server is going down; this window now says so and offers to start it again.
            apagado = true
            mostrar(.apagado)
        } else if let ruta = enviarAlCargar, u.path == "/ajustes" {
            enviarAlCargar = nil
            w.evaluateJavaScript("(document.querySelector('form[action=\"\(ruta)\"]')||{submit(){}}).submit()", completionHandler: nil)
        } else if let destino = irAlCargar {
            irAlCargar = nil
            ir(destino)
        }
    }

    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        let codigo = (e as NSError).code
        guard mostrando == nil, inicio != nil, !apagado,
              [NSURLErrorCannotConnectToHost, NSURLErrorNetworkConnectionLost].contains(codigo) else { return }
        fallo("Hunter dejó de responder: el servidor ya no está encendido.")
    }

    // MARK: enlaces y descargas

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url, let base = inicio else { decisionHandler(.allow); return }
        switch Destino.para(u, inicio: base) {
        case .dentro:
            if a.targetFrame == nil { w.load(a.request); decisionHandler(.cancel); return }
            // The page's own button: with Sparkle in the bundle the window answers it with the update dialog;
            // the server's route is never reached from here.
            if u.path == "/ajustes/buscar-version", a.request.httpMethod == "POST", let buscar = buscarActualizacion {
                decisionHandler(.cancel); buscar(); return
            }
            decisionHandler(a.shouldPerformDownload ? .download : .allow)
        case .navegador:
            // «Conectar Gmail» reaches here as the server's redirect to Google; the page that asked stays on screen.
            if Destino.esAccesoDeGmail(u, inicio: base) {
                iniciarAccesoDeGoogle(u) { [weak self] motivo in
                    self?.avisar("Google no se pudo abrir en esta ventana (\(motivo)). Puedes conectar Gmail desde tu navegador: "
                                 + "Mandar vacante → Abrir Hunter en mi navegador.")
                }
            } else {
                abrirExterno(u)
            }
            decisionHandler(.cancel)
        case .ignorar: decisionHandler(.cancel)
        }
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let adjunto = Destino.esAdjunto((r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition"))
        decisionHandler(r.canShowMIMEType && !adjunto ? .allow : .download)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, let base = inicio {
            switch Destino.para(u, inicio: base) {
            case .dentro: w.load(a.request)
            case .navegador: abrirExterno(u)
            case .ignorar: break
            }
        }
        return nil
    }
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }

    /// WKDownload refuses a destination that already exists, but the save panel lets the person
    /// confirm replacing a file. The bytes land in a hidden file beside the destination (same
    /// volume, so the swap is atomic) and replace it only if the person confirmed a replacement.
    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler: @escaping (URL?) -> Void) {
        var elegida = elegirDestino(name)
        while let e = elegida, name.hasPrefix("Hunter-datos-"), enICloud(e.url.deletingLastPathComponent()),
              elegirOtraCarpeta(e.url.deletingLastPathComponent()) {
            elegida = elegirDestino(name)
        }
        guard let eleccion = elegida else { completionHandler(nil); return }
        let destino = eleccion.url
        let temporal = destino.deletingLastPathComponent()
            .appendingPathComponent(".\(destino.lastPathComponent).hunter-\(UUID().uuidString)")
        descargas[ObjectIdentifier(d)] = (temporal, destino, eleccion.visto)
        completionHandler(temporal)
    }
    /// iCloud Drive's own folder (com~apple~CloudDocs) and the app folders beside it (Pages, Numbers...) carry no
    /// file-provider attribute on macOS (only Desktop and Documents do), so everything under ~/Library/Mobile Documents
    /// is recognised by where it lives. `raiz` is a parameter for the tests only.
    static func carpetaEnICloud(_ url: URL, raiz: String = NSHomeDirectory() + "/Library/Mobile Documents") -> Bool {
        let dentro = { (p: String) in p == raiz || p.hasPrefix(raiz + "/") }
        if dentro(url.standardizedFileURL.path) || dentro(url.resolvingSymlinksInPath().path) { return true }
        var actual = url.standardizedFileURL
        while actual.path != "/" {
            let n = getxattr(actual.path, "com.apple.file-provider-domain-id", nil, 0, 0, 0)
            if n > 0 {
                var buffer = [UInt8](repeating: 0, count: n)
                getxattr(actual.path, "com.apple.file-provider-domain-id", &buffer, n, 0, 0)
                if String(decoding: buffer, as: UTF8.self).contains("CloudDocs") { return true }
            }
            actual.deleteLastPathComponent()
        }
        return false
    }
    /// The first link or special file a chosen folder holds where a data package would read it (data/, Opportunities/,
    /// recordings/, at the top or one folder down); the page receives the bytes of what a link points to, so the window
    /// refuses the pick instead. Code, .git and the like are never sent, so they are not looked at.
    static func primerNoRegular(_ carpeta: URL) -> String? {
        let tops: Set<String> = ["data", "Opportunities", "recordings"]
        // The same exclusions as datos_zip.py (tests/test_ventana.py builds this folder from its constants): what a
        // Mac rebuilds or keeps for itself is never sent, so its links (the transcription environment's bin/python) are no reason to refuse.
        let carpetasFuera: Set<String> = ["respaldos", "models", "transcription-env", "tmp", "__pycache__", "ofertas-cifradas", "antes-de-importar"]
        let sufijosFuera = [".lock", ".log", ".tmp", ".saving"]
        let prefijosFuera = [".private-", "portales.json.corrupt-", "portales_uso.jsonl.corrupt-"]
        let deEstaMac: Set<String> = ["data/gmail_state.json", "data/phone.json", "data/apns.json", "data/prellenado/navegador.json", "data/prellenado/envio/permisos.json", "data/prellenado/envio/intentos.json", "data/prellenado/portales.json", "data/prellenado/portales_uso.jsonl", "data/import_record.json"]
        let fm = FileManager.default
        guard let it = fm.enumerator(at: carpeta, includingPropertiesForKeys: [.isSymbolicLinkKey, .isRegularFileKey, .isDirectoryKey]) else { return nil }
        let base = carpeta.standardizedFileURL.path
        for case let u as URL in it {
            let rel = String(u.standardizedFileURL.path.dropFirst(base.count + 1))
            let parts = rel.split(separator: "/").map(String.init)
            let v = try? u.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey, .isDirectoryKey])
            let inTop = parts.firstIndex(where: { tops.contains($0) }).map { $0 <= 1 } ?? false
            if !inTop {
                if v?.isDirectory == true && !(v?.isSymbolicLink ?? false) && parts.count >= 2 { it.skipDescendants() }
                continue
            }
            let desdeTop = parts[parts.firstIndex(where: { tops.contains($0) })!...].joined(separator: "/")
            let nombre = parts.last ?? ""
            if deEstaMac.contains(desdeTop) || nombre == ".DS_Store" || sufijosFuera.contains(where: { nombre.hasSuffix($0) }) || prefijosFuera.contains(where: { nombre.hasPrefix($0) }) { continue }
            if carpetasFuera.contains(nombre) { it.skipDescendants(); continue }
            if v?.isSymbolicLink == true || (v?.isRegularFile != true && v?.isDirectory != true) { return rel }
        }
        return nil
    }
    /// Which file is at `url` right now (nil if none or unreadable): the panel's confirmation covers
    /// only this one. A file put in its place can reuse the old inode number, so the time and size
    /// count too. A volume that gives no file identifier cannot tell two files apart, so then every
    /// read is unique and nothing ever matches: no file is replaced or deleted on that evidence.
    static func identidad(_ url: URL) -> String? {
        // A URL object caches what it read, so each read goes through a new one.
        guard let v = try? URL(fileURLWithPath: url.path).resourceValues(forKeys: [.fileResourceIdentifierKey, .contentModificationDateKey, .fileSizeKey])
        else { return nil }
        return huella(v.fileResourceIdentifier, v.contentModificationDate, v.fileSize)
    }
    static func huella(_ id: Any?, _ fecha: Date?, _ tamano: Int?) -> String {
        guard let id else { return "sin-identificador-\(UUID().uuidString)" }
        return "\(id)|\(fecha?.timeIntervalSinceReferenceDate ?? 0)|\(tamano ?? -1)"
    }
    func downloadDidFinish(_ d: WKDownload) {
        guard let (temporal, destino, autorizado) = descargas.removeValue(forKey: ObjectIdentifier(d)) else { return }
        let fm = FileManager.default
        var temporalAjeno = false  // the file at `temporal` is no longer ours: it is kept, never deleted
        do {
            if fm.fileExists(atPath: destino.path) {
                // Checking the file and then replacing it are two steps, so a file swapped in between
                // would be deleted unseen. The replaced file is kept under a hidden name, checked against
                // what the person confirmed, and only then dropped; any other file is put back, and
                // nothing here ever overwrites or deletes a file it did not verify as its own.
                guard let ok = autorizado else { throw CocoaError(.fileWriteFileExists) }
                let nuestra = Ventana.identidad(temporal)
                let previo = destino.deletingLastPathComponent()
                    .appendingPathComponent(".\(destino.lastPathComponent).hunter-previo-\(UUID().uuidString)")
                _ = try fm.replaceItemAt(destino, withItemAt: temporal, backupItemName: previo.lastPathComponent,
                                         options: .withoutDeletingBackupItem)
                // `temporal` is free now and another program may take the name before the recovery
                // below: nothing at that name is verified as ours until it is checked again.
                temporalAjeno = true
                trasReemplazar(temporal)
                if Ventana.identidad(previo) == ok {
                    try? fm.removeItem(at: previo)
                } else {
                    try fm.moveItem(at: destino, to: temporal)  // our copy steps aside (a rename: nothing is overwritten)
                    temporalAjeno = nuestra == nil || Ventana.identidad(temporal) != nuestra
                    trasApartar(destino)
                    do { try fm.moveItem(at: previo, to: destino) } catch {  // fails if something else is at the destination
                        throw NSError(domain: "Hunter", code: 1, userInfo: [NSLocalizedDescriptionKey:
                            "otro archivo ocupaba ese lugar y quedó guardado como \(previo.lastPathComponent)"])
                    }
                    throw CocoaError(.fileWriteFileExists)
                }
            } else {
                try fm.moveItem(at: temporal, to: destino)  // fails, instead of replacing, if a file appeared meanwhile
            }
        } catch {
            if !temporalAjeno { try? fm.removeItem(at: temporal) }
            avisarDescarga("No pude guardar \(destino.lastPathComponent); no borré ningún archivo que no fuera mío: \(error.localizedDescription)")
        }
    }
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        if let (temporal, destino, _) = descargas.removeValue(forKey: ObjectIdentifier(d)) {
            try? FileManager.default.removeItem(at: temporal)
            avisarDescarga("No se pudo descargar \(destino.lastPathComponent): \(e.localizedDescription)")
        }
    }
    func avisarDescarga(_ texto: String) { avisar(texto) }

    // <input type=file> for imports; alert/confirm/prompt from the pages.
    func webView(_ w: WKWebView, runOpenPanelWith o: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard let urls = elegirArchivos(o) else { completionHandler(nil); return }
        for u in urls where (try? u.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true {
            if let malo = Ventana.primerNoRegular(u) {
                avisar("No importé la carpeta: «\(malo)» es un enlace o un archivo especial. Hunter solo importa archivos normales.")
                completionHandler(nil)
                return
            }
        }
        completionHandler(urls)
    }
    // Spoken practice records the answer here; only Hunter's own origin gets the microphone, never a camera.
    func webView(_ w: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame f: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        guard let base = inicio, Destino.permiteMicrofono(esquema: origin.`protocol`, host: origin.host, puerto: origin.port, soloAudio: type == .microphone, inicio: base) else {
            decisionHandler(.deny); return
        }
        decisionHandler(.grant)
    }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.runModal(); completionHandler()
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.addButton(withTitle: "Cancelar")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
}
