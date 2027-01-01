// Hunter's form window: the application page of one role, in the WebKit of the Mac, filled on load with the same
// form.js the Chrome extension uses. The person reviews it and presses Enviar, or has given Hunter a permission for that one role (see tratarEnvio); nothing else here submits or clicks, except the one Sign In of a company portal the person saved a password for (FormularioEntrar.swift, once per portal, after Touch ID) and, on a confirmed Workday application step only, the one «Save and Continue» of avanzar_ventana.js (never on Review; docs/prellenado.md «Advancing steps»). A window of «Adelantar sin ti hasta Revisión» does the same behind the person's windows.
// The page runs in WebKit's page world. form.js and puente_ventana.js run in a content world of their own, the only
// one with a message handler, so the page cannot reach it. Each fill is asked of Hunter's server with the credential the
// launcher handed this window (Servidor), never from the page, and with the address WebKit reports, never one the page gave.
import AppKit
import WebKit

/// Hunter's own door for this window: /llenar/ventana/*, loopback only, the credential in a header the page never sees.
final class ServidorDeVentana {
    let base: URL
    private let clave: String
    private let sesion = URLSession(configuration: .ephemeral)
    init(base: URL, clave: String) { self.base = base; self.clave = clave }

    /// `fin` runs on the main queue with the HTTP status (0 when nothing answered) and the JSON object of the answer.
    func pedir(_ ruta: String, _ cuerpo: [String: Any], espera: TimeInterval = 60, _ fin: @escaping (Int, [String: Any]) -> Void) {
        guard let url = URL(string: ruta, relativeTo: base)?.absoluteURL,
              let datos = try? JSONSerialization.data(withJSONObject: cuerpo) else { fin(0, [:]); return }
        var pedido = URLRequest(url: url, timeoutInterval: espera)
        pedido.httpMethod = "POST"
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        pedido.setValue(clave, forHTTPHeaderField: "X-Ventana-Clave")
        pedido.httpBody = datos
        sesion.dataTask(with: pedido) { datos, respuesta, error in
            let estado = error == nil ? (respuesta as? HTTPURLResponse)?.statusCode ?? 0 : 0
            let json = datos.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
            DispatchQueue.main.async { fin(estado, json) }
        }.resume()
    }
}

final class VentanaFormulario: NSObject, NSWindowDelegate, NSToolbarDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    static let mundo = WKContentWorld.world(name: "hunter-llenado")
    /// WebKit asks macOS about the microphone before it asks the UI delegate, so an employer's page could raise Hunter's own
    /// «quiere acceder al micrófono» prompt. This page-world script, in every frame from the first moment, rejects the
    /// request first; the delegate's `.deny` stays as the hard guard.
    static let sinMicrofono = """
    (function () {
      var no = function () { return Promise.reject(new DOMException('Hunter no deja que una página de una empresa use el micrófono ni la cámara.', 'NotAllowedError')); };
      try { if (navigator.mediaDevices) { [navigator.mediaDevices, Object.getPrototypeOf(navigator.mediaDevices)].forEach(function (o) { Object.defineProperty(o, 'getUserMedia', { value: no, configurable: false, writable: false }); }); } } catch (e) {}
    })();
    """
    let servidor: ServidorDeVentana
    let clave: String          // the role's key
    let window: NSWindow
    let web: WKWebView
    /// Which page load of this window is on screen: the server spends one pass per role and load.
    private(set) var carga = UUID().uuidString
    /// Set when the window closes: no sign-in attempt that was waiting (Touch ID, the Keychain, the server) goes on after it.
    private(set) var cerrada = false
    /// The result line of a sign-in attempt whose page went on before the line could be shown: a later page shows it, without any press.
    var avisoPendiente: String?
    var alCerrar: ((VentanaFormulario) -> Void)?
    /// Opened by «Adelantar sin ti hasta Revisión» (Ventana.adelantar): behind the person's windows, never made key, and telling
    /// Hunter's server in one word (adelanto_ventana.js) how far it got; `alAdelantar` hears each word once the server has it.
    let adelantada: Bool
    var alAdelantar: ((VentanaFormulario) -> Void)?
    /// The person has had this window in front (a press of «Llenar en Hunter», or a click on it).
    private(set) var mostrada = false
    /// A window working ahead that the person has not looked at asks nothing: a dialog would come up over the window they type
    /// in and take their next key. What it would ask stays theirs for when they open it.
    var enSegundoPlano: Bool { adelantada && !mostrada }
    /// The toolbar's arrows, kept so they can mirror WebKit's history: with nowhere to go they are dim, as in the main window.
    private(set) var botonAtras: NSToolbarItem?
    private(set) var botonAdelante: NSToolbarItem?
    private var observadores: [NSKeyValueObservation] = []
    /// The PDFs Hunter's server answered for this page load, by the bridge's name for them ("resume", "note"): the only
    /// files this window ever hands to a page.
    private var archivos: [String: (nombre: String, datos: Data)] = [:]
    /// The one open panel a hand-off may answer, set only while the window's call into that frame runs, with the PDF it hands.
    /// Its copy is written only when WebKit asks for that panel: a hand-off the bridge declines (a field that already holds
    /// a file, a hand-off the person cancelled, a picker that does not open) leaves no copy of the CV on the Mac.
    private var entrega: (marco: WKFrameInfo, archivo: (nombre: String, datos: Data))?
    private var entregada = false
    private var eligiendo = false  // the person's own file panel is open
    /// This window's private folder (0700) of the copies it handed to the page, each 0600 in a folder of its own. WebKit
    /// reads a chosen file from its path when the page sends it, so they stay until the window closes or Hunter quits.
    private(set) var carpetaDeCopias: URL?

    // What touches the person's Mac outside this window; tests/ventana_harness replaces them.
    /// Where that folder is made: the person's own temporary folder.
    var temporal: URL = FileManager.default.temporaryDirectory
    var permitir: (URL) -> Bool = DestinoFormulario.permite
    /// How the page is loaded; a test window answers an address from a page of its own instead of the network.
    var cargar: (WKWebView, URL) -> Void = { web, url in web.load(URLRequest(url: url)) }
    /// The address Hunter's server is told for a page. The app reports what WebKit shows, unchanged; the harness maps its
    /// loopback fixture pages onto the employer addresses they stand for.
    var direccionAlServidor: (URL) -> URL = { $0 }
    var abrirExterno: (URL) -> Void = { NSWorkspace.shared.open($0) }
    var avisar: (String) -> Void = { texto in
        let a = NSAlert(); a.messageText = "Hunter"; a.informativeText = texto; a.addButton(withTitle: "Aceptar"); a.runModal()
    }
    /// A page outside the known systems and off the site of the role's posting fills only after the person says yes to
    /// its host by name (PreguntaDeSitio).
    var confirmarSitio: (String, String) -> Bool = { sitio, texto in
        PreguntaDeSitio.llena(PreguntaDeSitio.alerta(sitio: sitio, texto: texto).runModal())
    }
    var elegirArchivos: (WKOpenPanelParameters) -> [URL]? = { o in
        let p = NSOpenPanel()
        p.allowsMultipleSelection = o.allowsMultipleSelection
        return p.runModal() == .OK ? p.urls : nil
    }

    init(servidor: ServidorDeVentana, clave: String, titulo: String, scripts: [String], almacen: WKWebsiteDataStore, adelantada: Bool = false) {
        self.servidor = servidor
        self.clave = clave
        self.adelantada = adelantada
        let c = WKWebViewConfiguration()
        c.websiteDataStore = almacen
        // A window behind the others is hidden to WebKit, which would otherwise slow its timers while it fills and advances.
        if adelantada, #available(macOS 14.0, *) { c.preferences.inactiveSchedulingPolicy = WKPreferences.InactiveSchedulingPolicy.none }
        c.userContentController.addUserScript(WKUserScript(source: VentanaFormulario.sinMicrofono, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        for fuente in scripts {
            c.userContentController.addUserScript(WKUserScript(source: fuente, injectionTime: .atDocumentEnd,
                                                               forMainFrameOnly: false, in: VentanaFormulario.mundo))
        }
        web = WKWebView(frame: .zero, configuration: c)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        super.init()
        c.userContentController.addScriptMessageHandler(self, contentWorld: VentanaFormulario.mundo, name: "hunter")
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        window.title = titulo
        window.contentMinSize = NSSize(width: 480, height: 600)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = web
        let barra = NSToolbar(identifier: "formulario")
        barra.delegate = self
        barra.displayMode = .iconAndLabel
        barra.allowsUserCustomization = false
        window.toolbar = barra
        window.toolbarStyle = .unifiedCompact
        observadores = [
            web.observe(\.canGoBack, options: [.initial, .new]) { [weak self] w, _ in self?.botonAtras?.isEnabled = w.canGoBack },
            web.observe(\.canGoForward, options: [.initial, .new]) { [weak self] w, _ in self?.botonAdelante?.isEnabled = w.canGoForward },
        ]
    }

    /// A second press of «Llenar en Hunter» for this role brings this window forward instead of opening another.
    func traerAlFrente(_ traer: () -> Void) {
        mostrada = true
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        traer()
        // The person may have given this role's permission since the window opened: the bridge asks once, no timer.
        web.evaluateJavaScript("void (globalThis.HunterPuente && globalThis.HunterPuente.resume && globalThis.HunterPuente.resume())",
                               in: nil, in: VentanaFormulario.mundo) { _ in }
    }

    func abrir(_ url: URL, colocar: (NSWindow) -> Void, traerAlFrente: () -> Void) {
        guard permitir(url) else { avisar("Hunter solo abre páginas https que no sean de LinkedIn."); return }
        mostrada = true
        colocar(window)
        window.makeKeyAndOrderFront(nil)
        traerAlFrente()
        cargar(web, url)
    }

    /// «Adelantar»: the page loads in a window put behind every other, which neither takes the keyboard nor brings Hunter
    /// forward. An address no form window opens closes it at once.
    func abrirDetras(_ url: URL, colocar: (NSWindow) -> Void) {
        guard permitir(url) else { alCerrarseDice = "no_abrio"; window.close(); return }
        colocar(window)
        window.orderBack(nil)
        cargar(web, url)
    }
    /// What Hunter's server is told when a window working ahead closes.
    private var alCerrarseDice = "cerrada"
    private var cargada = false

    /// One word of how far this window working ahead got; `alAdelantar` hears it once the server has it.
    private func informarAdelanto(_ estado: String, _ n: Int = 0) {
        servidor.pedir("/llenar/ventana/adelanto", ["paso": "estado", "key": clave, "estado": estado, "n": n]) { [weak self] _, _ in
            guard let self = self, !self.cerrada else { return }
            self.alAdelantar?(self)
        }
    }

    func windowDidBecomeKey(_ n: Notification) { mostrada = true }

    /// A turn of the form agent waiting for the model when the load it belongs to ends (window closed, page replaced): Hunter
    /// is told, so no further request of that turn goes out. A request already sent is not taken back.
    private var agenteEnCurso = false
    /// Which request is the one in flight: a stopped turn's late reply must not clear the flag of the turn that replaced it.
    private var turnoNumero = 0
    private func detenerTurno() {
        guard agenteEnCurso else { return }
        agenteEnCurso = false
        servidor.pedir("/llenar/ventana/agente", ["key": clave, "load": carga, "stop": true]) { _, _ in }
    }

    func windowWillClose(_ n: Notification) {
        cerrada = true
        detenerTurno()
        if adelantada { servidor.pedir("/llenar/ventana/adelanto", ["paso": "estado", "key": clave, "estado": alCerrarseDice]) { _, _ in } }
        web.navigationDelegate = nil
        web.uiDelegate = nil
        web.configuration.userContentController.removeAllScriptMessageHandlers()
        borrarCopias()
        alCerrar?(self)
    }

    // MARK: toolbar

    func toolbarDefaultItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] { [.init("atras"), .init("adelante"), .flexibleSpace, .init("chrome")] }
    func toolbarAllowedItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] { toolbarDefaultItemIdentifiers(t) }
    func toolbar(_ t: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier, willBeInsertedIntoToolbar: Bool) -> NSToolbarItem? {
        let (simbolo, etiqueta, accion): (String, String, Selector)
        switch id.rawValue {
        case "atras": (simbolo, etiqueta, accion) = ("chevron.left", "Atrás", #selector(atras))
        case "adelante": (simbolo, etiqueta, accion) = ("chevron.right", "Adelante", #selector(adelante))
        case "chrome": (simbolo, etiqueta, accion) = ("arrow.up.forward.app", "Abrir en Chrome", #selector(abrirEnChrome))
        default: return nil
        }
        let i = NSToolbarItem(itemIdentifier: id)
        i.image = NSImage(systemSymbolName: simbolo, accessibilityDescription: etiqueta)
        i.label = etiqueta
        i.toolTip = etiqueta
        i.target = self
        i.action = accion
        if id.rawValue == "atras" || id.rawValue == "adelante" {
            i.autovalidates = false  // otherwise the toolbar re-enables an item that has a target and action
            i.isEnabled = id.rawValue == "atras" ? web.canGoBack : web.canGoForward
            if id.rawValue == "atras" { botonAtras = i } else { botonAdelante = i }
        }
        return i
    }
    @objc func atras() { web.goBack() }
    @objc func adelante() { web.goForward() }
    /// Hands the page on screen to the person's default browser; their own sign-ins and extensions live there.
    @objc func abrirEnChrome() {
        guard let u = web.url, permitir(u) else { return }
        abrirExterno(u)
    }

    // MARK: navigation: https only, never LinkedIn, no downloads

    func webView(_ w: WKWebView, didCommit n: WKNavigation!) { detenerTurno(); carga = UUID().uuidString; archivos = [:]; cargada = true }

    /// A window working ahead whose first page never came (no network, an address refused on the way) says so, and the run goes on.
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        guard adelantada, !cargada, (e as NSError).code != NSURLErrorCancelled else { return }
        informarAdelanto("no_abrio")
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { mostrarAvisoPendiente() }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url else { decisionHandler(.cancel); return }
        // about:blank and about:srcdoc are the frames a page makes before it fills them; any other address must pass the rule, in every frame.
        if ["about:blank", "about:srcdoc"].contains(u.absoluteString) { decisionHandler(.allow); return }
        if !permitir(u) || a.shouldPerformDownload { decisionHandler(.cancel); return }
        // Reload and Back/Forward on a page that came from a POST would send the application again, with no permission asked.
        if a.navigationType == .formResubmitted {
            decisionHandler(.cancel)
            avisar("Esta página es la respuesta a un envío. Hunter no repite la solicitud.")
            return
        }
        if a.targetFrame == nil { w.load(a.request); decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let adjunto = Destino.esAdjunto((r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition"))
        decisionHandler(r.canShowMIMEType && !adjunto ? .allow : .cancel)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, permitir(u) { w.load(a.request) }
        return nil
    }
    // An employer's page never gets the microphone or camera: only the main window's own origin records spoken practice.
    func webView(_ w: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame f: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(.deny)
    }
    func webView(_ w: WKWebView, runOpenPanelWith o: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        if let e = entrega, VentanaFormulario.mismoMarco(e.marco, f) {
            entrega = nil
            // No copy, no file: the hand-off reports nothing handed, and form.js makes the file in the page instead.
            guard let copia = copiar(e.archivo) else { completionHandler(nil); return }
            entregada = true
            completionHandler([copia])
            return
        }
        eligiendo = true
        let elegidos = elegirArchivos(o)
        eligiendo = false
        completionHandler(elegidos)
    }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        if enSegundoPlano { completionHandler(); return }
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.runModal(); completionHandler()
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        if enSegundoPlano { completionHandler(false); return }  // no, the answer that leaves the page as it is
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.addButton(withTitle: "Cancelar")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    // MARK: what the bridge asks

    /// Only the bridge of this world asks, and only about the frame it runs in. The reply is what Hunter answered.
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage, replyHandler: @escaping (Any?, String?) -> Void) {
        if m.world == VentanaFormulario.mundo, let cuerpo = m.body as? [String: Any], let tipo = cuerpo["type"] as? String,
           VentanaFormulario.mensajesDeEnvio.contains(tipo) {
            tratarEnvio(tipo, cuerpo, m, replyHandler)
            return
        }
        // «Adelantar»: one word of how far this window got, from the top frame; only a window opened to work ahead tells it.
        if m.world == VentanaFormulario.mundo, let cuerpo = m.body as? [String: Any], cuerpo["type"] as? String == "adelanto" {
            replyHandler(["ok": true], nil)
            if adelantada, m.frameInfo.isMainFrame, let estado = cuerpo["estado"] as? String { informarAdelanto(estado, (cuerpo["n"] as? Int) ?? 0) }
            return
        }
        // A saved portal's sign-in, or a create-account page (FormularioEntrar.swift): the top frame asks, Hunter's server and this window decide.
        if m.world == VentanaFormulario.mundo, let cuerpo = m.body as? [String: Any], cuerpo["type"] as? String == "entrar" {
            tratarEntrada(m, replyHandler)
            return
        }
        guard m.world == VentanaFormulario.mundo, let cuerpo = m.body as? [String: Any], let tipo = cuerpo["type"] as? String,
              tipo == "fill" || tipo == "agent" || tipo == "attach", let marco = m.frameInfo.request.url ?? web.url, permitir(marco)
        else { replyHandler(nil, "Petición no válida."); return }
        if tipo == "attach" { entregar(cuerpo, en: m.frameInfo, replyHandler); return }
        // The form agent's turn (`agente` on the server) carries no fields: the server kept what this load's fill described.
        if tipo == "agent" {
            let pedido: [String: Any] = ["key": clave, "load": carga, "url": sinFragmento(direccionAlServidor(m.frameInfo.isMainFrame ? (web.url ?? marco) : marco)),
                                         "main": m.frameInfo.isMainFrame, "scope": (cuerpo["scope"] as? [Any]) ?? [],
                                         "stop": (cuerpo["stop"] as? Bool) ?? false]
            let numero = turnoNumero + 1
            if pedido["stop"] as? Bool != true && m.frameInfo.isMainFrame { turnoNumero = numero; agenteEnCurso = true }
            servidor.pedir("/llenar/ventana/agente", pedido, espera: 170) { [weak self] estado, json in
                if pedido["stop"] as? Bool != true, self?.turnoNumero == numero { self?.agenteEnCurso = false }
                if estado == 200 { replyHandler(json.merging(["ok": true]) { a, _ in a }, nil); return }
                if estado == 403 { replyHandler(["ok": false, "quiet": true], nil); return }
                replyHandler(["ok": false, "error": (json["error"] as? String) ?? "Hunter no respondió."], nil)
            }
            return
        }
        guard let campos = cuerpo["fields"] as? [Any] else { replyHandler(nil, "Petición no válida."); return }
        let direccion = direccionAlServidor(m.frameInfo.isMainFrame ? (web.url ?? marco) : marco)
        let pedido: [String: Any] = ["key": clave, "load": carga, "url": sinFragmento(direccion), "main": m.frameInfo.isMainFrame, "fields": campos,
                                     "only": (cuerpo["only"] as? Bool) ?? false]
        let cargaPedida = carga
        let responder: (Int, [String: Any]) -> Void = { [weak self] estado, json in
            // 403 is «no pass for this load»: the page was opened without Llenar en Hunter, or already filled.
            if estado == 403 { replyHandler(["ok": false, "quiet": true], nil); return }
            if estado == 200 {
                if let self = self, self.carga == cargaPedida { self.recordar(json) }
                replyHandler(json.merging(["ok": true]) { a, _ in a }, nil)
                return
            }
            replyHandler(["ok": false, "error": (json["error"] as? String) ?? "Hunter no respondió."], nil)
        }
        servidor.pedir("/llenar/ventana/llenar", pedido) { [weak self] estado, json in
            // 409 names a host off the role's site; the pass stays unspent until the person says yes to that host.
            guard estado == 409, let sitio = json["confirm"] as? String, let self = self else { responder(estado, json); return }
            guard !self.enSegundoPlano, self.confirmarSitio(sitio, (json["error"] as? String) ?? "") else { replyHandler(["ok": false, "quiet": true], nil); return }
            self.servidor.pedir("/llenar/ventana/llenar", pedido.merging(["confirm": sitio]) { _, b in b }, responder)
        }
    }

    /// The messages about sending (enviar, medida, clic, resultado). Only the main frame asks, and Hunter's server decides each one: `enviar` is
    /// answered with enviar_ventana.js only when the role holds a live permission and every condition holds (a refusal
    /// carries its reason, no permission is silence), and that text runs here, in the content world, never in the page's.
    static let mensajesDeEnvio: Set<String> = ["enviar", "medida", "clic", "resultado"]
    private func tratarEnvio(_ tipo: String, _ cuerpo: [String: Any], _ m: WKScriptMessage, _ replyHandler: @escaping (Any?, String?) -> Void) {
        guard m.frameInfo.isMainFrame else { replyHandler(["ok": false, "quiet": true], nil); return }
        guard let marco = web.url, permitir(marco) else {
            replyHandler(["ok": false, "error": "Hunter no puede comprobar esta página."], nil)
            return
        }
        var pedido: [String: Any] = ["key": clave, "load": carga, "url": sinFragmento(direccionAlServidor(marco))]
        for campo in ["reading", "changed", "confirmed", "attempt", "outcome", "sent", "forbids", "fields", "click", "complete"] {
            if let valor = cuerpo[campo] { pedido[campo] = valor }
        }
        servidor.pedir("/llenar/ventana/\(tipo)", pedido) { [weak self] estado, json in
            guard let self = self else { replyHandler(["ok": false, "quiet": true], nil); return }
            // Only a completed application-level refusal proves the last word was no.
            if estado == 403 { replyHandler(["ok": false, "quiet": true], nil); return }
            guard estado == 200 else {
                replyHandler(["ok": false, "error": (json["error"] as? String) ?? "Hunter no respondió."], nil)
                return
            }
            if let guion = json["script"] as? String {
                // A failed evaluation does not establish whether the page received a click.
                self.web.evaluateJavaScript(guion, in: m.frameInfo, in: VentanaFormulario.mundo) { resultado in
                    if case .failure = resultado {
                        replyHandler(["ok": false, "outcome": "desconocida"], nil)
                    } else {
                        replyHandler(["ok": true], nil)
                    }
                }
            } else if json["uncertain"] as? Bool == true, let reason = json["reason"] as? String, !reason.isEmpty {
                // A click already on record: the page must not add «ready for your click» to «don't repeat it».
                replyHandler(["ok": false, "uncertain": true, "reason": reason], nil)
            } else if json["ok"] as? Bool == false, let reason = json["reason"] as? String, !reason.isEmpty {
                replyHandler(["ok": false, "refused": true, "reason": reason], nil)
            } else {
                replyHandler(json.merging(["ok": json["ok"] as? Bool ?? false]) { a, _ in a }, nil)
            }
        }
    }
    func sinFragmento(_ u: URL) -> String {
        var partes = URLComponents(url: u, resolvingAgainstBaseURL: false)
        partes?.fragment = nil
        return partes?.string ?? u.absoluteString
    }

    // MARK: the PDFs, handed to the page's file fields

    private func recordar(_ respuesta: [String: Any]) {
        for (cual, clave) in [("resume", "file"), ("note", "note_file")] {
            guard let a = respuesta[clave] as? [String: Any], let nombre = a["name"] as? String,
                  let datos = (a["data"] as? String).flatMap({ Data(base64Encoded: $0) }) else { continue }
            archivos[cual] = (nombre, datos)
        }
    }

    /// The bridge asks for one of this load's PDFs in the field it marked. A file a page script makes has no path, and an
    /// older WebKit (macOS 15's) then paints a name of its own beside the field, com.apple.WebKit.WebContent.xpc. So the PDF
    /// goes in through WebKit's own file chooser, answered here with a copy and no panel, as a file the person picks: the
    /// field shows its name. WebKit opens the chooser only for a user gesture, which a script the app runs counts as.
    private func entregar(_ cuerpo: [String: Any], en marco: WKFrameInfo, _ responder: @escaping (Any?, String?) -> Void) {
        // The person already opened their own panel: Hunter's copy never goes over what they are choosing, and the bridge is told why.
        if eligiendo { responder(["handed": false, "choosing": true], nil); return }
        guard entrega == nil, let cual = cuerpo["which"] as? String, let a = archivos[cual], let marca = cuerpo["token"] as? String,
              VentanaFormulario.nombreDeCopia(a.nombre) else { responder(["handed": false], nil); return }
        entrega = (marco, a)
        entregada = false
        web.callAsyncJavaScript("return globalThis.HunterEntrega(marca)", arguments: ["marca": marca], in: marco,
                                in: VentanaFormulario.mundo) { [weak self] r in
            guard let self = self else { responder(["handed": false], nil); return }
            // WebKit asks for the panel while the call runs, and that request reaches this process before the call's
            // answer: from here on no panel is answered with the copy.
            let pedida = ((try? r.get()) as? Bool) == true && self.entregada
            self.entrega = nil
            responder(["handed": pedida], nil)
        }
    }

    /// A name a copy may take: one plain file name, never a path or a hidden file. Checked before the hand-off starts, so a
    /// PDF that could not be copied never opens the field's picker.
    static func nombreDeCopia(_ nombre: String) -> Bool {
        !nombre.isEmpty && !nombre.hasPrefix(".") && nombre == (nombre as NSString).lastPathComponent
    }

    /// A copy of one PDF under its own name, in a folder of its own: the CV and the note may share a name.
    private func copiar(_ a: (nombre: String, datos: Data)) -> URL? {
        let fm = FileManager.default
        guard VentanaFormulario.nombreDeCopia(a.nombre) else { return nil }
        if carpetaDeCopias == nil {
            VentanaFormulario.borrarCopiasHuerfanas(en: temporal)
            let c = temporal.appendingPathComponent("hunter-formulario-\(getpid())-\(UUID().uuidString)", isDirectory: true)
            guard (try? fm.createDirectory(at: c, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])) != nil
            else { return nil }
            carpetaDeCopias = c
        }
        guard let raiz = carpetaDeCopias else { return nil }
        let dentro = raiz.appendingPathComponent(UUID().uuidString, isDirectory: true)
        let copia = dentro.appendingPathComponent(a.nombre)
        guard (try? fm.createDirectory(at: dentro, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])) != nil,
              fm.createFile(atPath: copia.path, contents: a.datos, attributes: [.posixPermissions: 0o600]) else { return nil }
        return copia
    }

    /// When the window closes or Hunter quits (Ventana.applicationWillTerminate).
    func borrarCopias() {
        if let c = carpetaDeCopias { try? FileManager.default.removeItem(at: c) }
        carpetaDeCopias = nil
    }

    /// The folders a Hunter left when it ended without closing its form windows (a crash). Each names the process that made
    /// it; one whose process is gone is removed, so no copy of a CV outlives its Hunter for long.
    static func borrarCopiasHuerfanas(en temporal: URL) {
        let fm = FileManager.default
        for nombre in (try? fm.contentsOfDirectory(atPath: temporal.path)) ?? [] {
            let partes = nombre.split(separator: "-", maxSplits: 3)
            guard partes.count == 4, partes[0] == "hunter", partes[1] == "formulario", let pid = pid_t(partes[2]), pid > 0,
                  kill(pid, 0) != 0, errno == ESRCH else { continue }
            try? fm.removeItem(at: temporal.appendingPathComponent(nombre))
        }
    }

    /// WKFrameInfo has no identity of its own in the public API: the same frame has the same place, address and origin.
    static func mismoMarco(_ a: WKFrameInfo, _ b: WKFrameInfo) -> Bool {
        a.isMainFrame == b.isMainFrame && a.request.url == b.request.url && a.securityOrigin.protocol == b.securityOrigin.protocol
            && a.securityOrigin.host == b.securityOrigin.host && a.securityOrigin.port == b.securityOrigin.port
    }
}
