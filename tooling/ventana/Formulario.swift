// Hunter's form window: the application page of one role, in the WebKit of the Mac, filled on load with the same
// form.js the Chrome extension uses. The person reviews it and presses Enviar, or has given Hunter a permission for that one role (see tratarEnvio); nothing else here submits or clicks.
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
    func pedir(_ ruta: String, _ cuerpo: [String: Any], _ fin: @escaping (Int, [String: Any]) -> Void) {
        guard let url = URL(string: ruta, relativeTo: base)?.absoluteURL,
              let datos = try? JSONSerialization.data(withJSONObject: cuerpo) else { fin(0, [:]); return }
        var pedido = URLRequest(url: url, timeoutInterval: 60)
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
    var alCerrar: ((VentanaFormulario) -> Void)?
    /// The toolbar's arrows, kept so they can mirror WebKit's history: with nowhere to go they are dim, as in the main window.
    private(set) var botonAtras: NSToolbarItem?
    private(set) var botonAdelante: NSToolbarItem?
    private var observadores: [NSKeyValueObservation] = []

    // What touches the person's Mac outside this window; tests/ventana_harness replaces them.
    var permitir: (URL) -> Bool = DestinoFormulario.permite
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

    init(servidor: ServidorDeVentana, clave: String, titulo: String, scripts: [String], almacen: WKWebsiteDataStore) {
        self.servidor = servidor
        self.clave = clave
        let c = WKWebViewConfiguration()
        c.websiteDataStore = almacen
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
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        traer()
        // The person may have given this role's permission since the window opened: the bridge asks once, no timer.
        web.evaluateJavaScript("void (globalThis.HunterPuente && globalThis.HunterPuente.resume && globalThis.HunterPuente.resume())",
                               in: nil, in: VentanaFormulario.mundo) { _ in }
    }

    func abrir(_ url: URL, colocar: (NSWindow) -> Void, traerAlFrente: () -> Void) {
        guard permitir(url) else { avisar("Hunter solo abre páginas https que no sean de LinkedIn."); return }
        colocar(window)
        window.makeKeyAndOrderFront(nil)
        traerAlFrente()
        web.load(URLRequest(url: url))
    }

    func windowWillClose(_ n: Notification) {
        web.navigationDelegate = nil
        web.uiDelegate = nil
        web.configuration.userContentController.removeAllScriptMessageHandlers()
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

    func webView(_ w: WKWebView, didCommit n: WKNavigation!) { carga = UUID().uuidString }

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
        completionHandler(elegirArchivos(o))
    }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.runModal(); completionHandler()
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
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
        guard m.world == VentanaFormulario.mundo, let cuerpo = m.body as? [String: Any], cuerpo["type"] as? String == "fill",
              let campos = cuerpo["fields"] as? [Any], let marco = m.frameInfo.request.url ?? web.url, permitir(marco)
        else { replyHandler(nil, "Petición no válida."); return }
        let direccion = direccionAlServidor(m.frameInfo.isMainFrame ? (web.url ?? marco) : marco)
        let pedido: [String: Any] = ["key": clave, "load": carga, "url": sinFragmento(direccion), "main": m.frameInfo.isMainFrame, "fields": campos]
        let responder: (Int, [String: Any]) -> Void = { estado, json in
            // 403 is «no pass for this load»: the page was opened without Llenar en Hunter, or already filled.
            if estado == 403 { replyHandler(["ok": false, "quiet": true], nil); return }
            if estado == 200 { replyHandler(json.merging(["ok": true]) { a, _ in a }, nil); return }
            replyHandler(["ok": false, "error": (json["error"] as? String) ?? "Hunter no respondió."], nil)
        }
        servidor.pedir("/llenar/ventana/llenar", pedido) { [weak self] estado, json in
            // 409 names a host off the role's site; the pass stays unspent until the person says yes to that host.
            guard estado == 409, let sitio = json["confirm"] as? String, let self = self else { responder(estado, json); return }
            guard self.confirmarSitio(sitio, (json["error"] as? String) ?? "") else { replyHandler(["ok": false, "quiet": true], nil); return }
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
    private func sinFragmento(_ u: URL) -> String {
        var partes = URLComponents(url: u, resolvingAgainstBaseURL: false)
        partes?.fragment = nil
        return partes?.string ?? u.absoluteString
    }
}
