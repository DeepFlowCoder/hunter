// Hunter's own window: the same pages the server already serves, in the WebKit of the Mac.
// The window only shows Hunter: it runs `servidor` (the same `app.sh abrir` as ever, which starts
// the server or reuses the one already up) to get the entry link, and then leaves the server alone.
// Closing the window or quitting never stops it; the page's Apagar does.
import AppKit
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

final class Ventana: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    let servidor: URL
    let plazoEntrada: TimeInterval
    var window: NSWindow!
    var web: WKWebView!
    var inicio: URL?
    var cola: [String] = []
    var pendiente = ""
    var fallado = false
    var senales: [DispatchSourceSignal] = []
    var descargas: [ObjectIdentifier: (temporal: URL, destino: URL, autorizado: String?)] = [:]

    // What touches the person's Mac outside this window. The app uses the defaults;
    // tests/ventana_harness replaces them to observe the same code without panels or a browser.
    var abrirExterno: (URL) -> Void = { NSWorkspace.shared.open($0) }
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
    var elegirArchivos: (WKOpenPanelParameters) -> [URL]? = { o in
        let p = NSOpenPanel()
        p.allowsMultipleSelection = o.allowsMultipleSelection
        p.canChooseDirectories = o.allowsDirectories
        return p.runModal() == .OK ? p.urls : nil
    }
    var mostrarFallo: ((String) -> Void)?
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
    }

    // MARK: arranque

    func applicationDidFinishLaunching(_ n: Notification) {
        NSApp.mainMenu = menu()
        web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Hunter"
        // Closing only hides the window: Hunter stays in the Dock and the server keeps running.
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("Hunter")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        arrancar()
        DispatchQueue.main.asyncAfter(deadline: .now() + plazoEntrada) { [weak self] in
            guard let s = self, s.inicio == nil else { return }
            s.fallo("Hunter tardó demasiado en abrir.\n\n" + s.cola.joined(separator: "\n"))
        }
        for s in [SIGTERM, SIGINT] {
            signal(s, SIG_IGN)
            let fuente = DispatchSource.makeSignalSource(signal: s, queue: .main)
            fuente.setEventHandler { NSApp.terminate(nil) }
            fuente.resume()
            senales.append(fuente)
        }
    }

    func menu() -> NSMenu {
        func hacer(_ titulo: String, _ items: [(String, Selector, String)], target: AnyObject? = nil) -> NSMenuItem {
            let m = NSMenu(title: titulo)
            for (t, s, k) in items { m.addItem(withTitle: t, action: s, keyEquivalent: k).target = target }
            let i = NSMenuItem(); i.submenu = m
            return i
        }
        let barra = NSMenu()
        barra.addItem(hacer("Hunter", [("Ocultar Hunter", #selector(NSApplication.hide(_:)), "h"),
                                       ("Salir de Hunter", #selector(NSApplication.terminate(_:)), "q")]))
        barra.addItem(hacer("Edición", [("Deshacer", Selector(("undo:")), "z"), ("Cortar", #selector(NSText.cut(_:)), "x"),
                                        ("Copiar", #selector(NSText.copy(_:)), "c"), ("Pegar", #selector(NSText.paste(_:)), "v"),
                                        ("Seleccionar todo", #selector(NSText.selectAll(_:)), "a")]))
        barra.addItem(hacer("Ver", [("Atrás", #selector(atras), "["), ("Adelante", #selector(adelante), "]"),
                                    ("Recargar", #selector(recargar), "r")], target: self))
        barra.addItem(hacer("Ventana", [("Minimizar", #selector(NSWindow.performMiniaturize(_:)), "m"),
                                        ("Cerrar ventana", #selector(NSWindow.performClose(_:)), "w")]))
        return barra
    }
    @objc func atras() { web.goBack() }
    @objc func adelante() { web.goForward() }
    @objc func recargar() { web.reload() }

    // MARK: el servidor

    func arrancar() {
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
                DispatchQueue.main.async { self?.leer(datos) }
            }
            DispatchQueue.main.async { self?.finDeSalida() }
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
        if inicio == nil, l.hasPrefix("http://127.0.0.1:"), l.contains("/entrar?t="), let u = URL(string: l) {
            inicio = u
            web.load(URLRequest(url: u))
            return
        }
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
        if let mostrar = mostrarFallo { mostrar(texto); return }
        let a = NSAlert()
        a.messageText = "Hunter"
        a.informativeText = texto
        a.alertStyle = .warning
        a.addButton(withTitle: "Cerrar")
        // A sheet, not runModal: a modal loop starves the main queue, so SIGTERM could not quit.
        a.beginSheetModal(for: window) { _ in NSApp.terminate(nil) }
    }

    func applicationWillTerminate(_ n: Notification) {
        for (_, d) in descargas { try? FileManager.default.removeItem(at: d.temporal) }  // no partial file stays beside the destination
        descargas.removeAll()
    }

    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows v: Bool) -> Bool {
        if !v { window.makeKeyAndOrderFront(nil) }
        return true
    }

    // MARK: enlaces y descargas

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = a.request.url, let base = inicio else { decisionHandler(.allow); return }
        switch Destino.para(u, inicio: base) {
        case .dentro:
            if a.targetFrame == nil { w.load(a.request); decisionHandler(.cancel); return }
            decisionHandler(a.shouldPerformDownload ? .download : .allow)
        case .navegador: abrirExterno(u); decisionHandler(.cancel)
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
        guard let eleccion = elegirDestino(name) else { completionHandler(nil); return }
        let destino = eleccion.url
        let temporal = destino.deletingLastPathComponent()
            .appendingPathComponent(".\(destino.lastPathComponent).hunter-\(UUID().uuidString)")
        descargas[ObjectIdentifier(d)] = (temporal, destino, eleccion.visto)
        completionHandler(temporal)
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
        completionHandler(elegirArchivos(o))
    }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.runModal(); completionHandler()
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "Aceptar"); a.addButton(withTitle: "Cancelar")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }
}
