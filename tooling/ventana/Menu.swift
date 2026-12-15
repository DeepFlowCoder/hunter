// The menu bar (34 commands, in Spanish) and what each command does. The window only shows Hunter:
// Apagar Hunter and Buscar versión nueva submit the page's own forms in Ajustes, so they take the
// same routes as the page's buttons (Buscar versión nueva opens Sparkle's dialog when the bundle carries it);
// nothing here starts, watches or stops a process.
import AppKit
import UserNotifications
import WebKit

extension Ventana {
    /// Marks the commands this file declares; AppKit adds some of its own (alternates, window tiling, feedback).
    static let idOrden = NSUserInterfaceItemIdentifier("hunter.orden")
    static let pasos: [CGFloat] = [0.5, 0.67, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3]

    func menu() -> NSMenu {
        func orden(_ titulo: String, _ accion: Selector?, _ tecla: String = "", _ mod: NSEvent.ModifierFlags = .command,
                   propio: Bool = false, tag: Int = 0, ruta: String? = nil) -> NSMenuItem {
            let i = NSMenuItem(title: titulo, action: accion, keyEquivalent: tecla)
            i.keyEquivalentModifierMask = mod
            if propio { i.target = self }
            i.tag = tag
            i.representedObject = ruta
            i.identifier = Ventana.idOrden
            return i
        }
        func menu(_ titulo: String, _ items: [NSMenuItem]) -> NSMenuItem {
            let m = NSMenu(title: titulo)
            items.forEach { m.addItem($0) }
            let i = NSMenuItem(title: titulo, action: nil, keyEquivalent: "")
            i.submenu = m
            return i
        }
        let sep = { NSMenuItem.separator() }
        let barra = NSMenu()
        barra.addItem(menu("Hunter", [
            orden("Acerca de Hunter", #selector(acerca), propio: true),
            orden("Buscar versión nueva…", #selector(buscarVersion), propio: true),
            sep(),
            orden("Ajustes…", #selector(ajustesPagina), ",", propio: true),
            sep(),
            orden("Ocultar Hunter", #selector(NSApplication.hide(_:)), "h"),
            orden("Ocultar otros", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            orden("Mostrar todo", #selector(NSApplication.unhideAllApplications(_:))),
            sep(),
            orden("Apagar Hunter", #selector(apagarHunter), propio: true),
            orden("Salir de Hunter", #selector(NSApplication.terminate(_:)), "q"),
        ]))
        barra.addItem(menu("Archivo", [
            orden("Mandar vacante", #selector(mandarVacante), "n", propio: true),
            orden("Cerrar ventana", #selector(NSWindow.performClose(_:)), "w"),
        ]))
        barra.addItem(menu("Edición", [
            orden("Deshacer", Selector(("undo:")), "z"),
            orden("Rehacer", Selector(("redo:")), "z", [.command, .shift]),
            sep(),
            orden("Cortar", #selector(NSText.cut(_:)), "x"),
            orden("Copiar", #selector(NSText.copy(_:)), "c"),
            orden("Pegar", #selector(NSText.paste(_:)), "v"),
            orden("Seleccionar todo", #selector(NSText.selectAll(_:)), "a"),
            sep(),
            orden("Buscar…", #selector(buscar), "f", propio: true),
            orden("Buscar siguiente", #selector(buscarSiguiente), "g", propio: true),
        ]))
        barra.addItem(menu("Ver", [
            orden("Atrás", #selector(atras), "[", propio: true),
            orden("Adelante", #selector(adelante), "]", propio: true),
            orden("Recargar", #selector(recargar), "r", propio: true),
            sep(),
            orden("Tamaño real", #selector(tamanoReal), "0", propio: true),
            orden("Acercar", #selector(acercar), "+", propio: true),
            orden("Alejar", #selector(alejar), "-", propio: true),
            sep(),
            orden("Pantalla completa", #selector(pantallaCompleta), "f", [.command, .control], propio: true),
        ]))
        barra.addItem(menu("Ir", [
            orden("Conversación", #selector(irDesdeMenu(_:)), "1", propio: true, ruta: "/"),
            orden("Proceso", #selector(irDesdeMenu(_:)), "2", propio: true, ruta: "/proceso"),
            orden("Historial", #selector(irDesdeMenu(_:)), "3", propio: true, ruta: "/historial"),
            orden("Biblioteca", #selector(irDesdeMenu(_:)), "4", propio: true, ruta: "/biblioteca"),
        ]))
        let ventana = menu("Ventana", [
            orden("Minimizar", #selector(NSWindow.performMiniaturize(_:)), "m"),
            orden("Zoom", #selector(NSWindow.performZoom(_:))),
            orden("Traer todo al frente", #selector(NSApplication.arrangeInFront(_:))),
        ])
        barra.addItem(ventana)
        let ayuda = menu("Ayuda", [
            orden("Guía de Hunter", #selector(abrirGuia), propio: true),
            orden("Ver el registro", #selector(verRegistro), propio: true),
        ])
        barra.addItem(ayuda)
        NSApp.windowsMenu = ventana.submenu
        NSApp.helpMenu = ayuda.submenu
        return barra
    }

    func validateMenuItem(_ i: NSMenuItem) -> Bool {
        let enPagina = inicio != nil && mostrando == nil
        switch i.action {
        case #selector(ajustesPagina), #selector(buscarVersion), #selector(mandarVacante), #selector(irDesdeMenu(_:)),
             #selector(apagarHunter), #selector(recargar), #selector(tamanoReal), #selector(buscar),
             #selector(buscarSiguiente): return enPagina
        case #selector(atras): return web?.canGoBack ?? false
        case #selector(adelante): return web?.canGoForward ?? false
        case #selector(acercar): return enPagina && web.pageZoom < Ventana.pasos.last!
        case #selector(alejar): return enPagina && web.pageZoom > Ventana.pasos.first!
        default: return true
        }
    }

    // MARK: Hunter

    @objc func acerca() { mostrarAcerca() }

    @objc func buscarVersion() {
        aviso?.empezarBusqueda()
        if let buscar = buscarActualizacion { buscar() } else { enviarDesdeAjustes("/ajustes/buscar-version") }
    }

    @objc func ajustesPagina() { ir("/ajustes") }

    /// Same route as the Apagar button of Ajustes: that page's own form (with its session token) is submitted.
    @objc func apagarHunter() {
        guard confirmarApagar() else { return }
        enviarDesdeAjustes("/apagar")
    }

    func enviarDesdeAjustes(_ ruta: String) {
        enviarAlCargar = ruta
        ir("/ajustes")
    }

    // MARK: Archivo, Ir

    @objc func mandarVacante() {
        web.evaluateJavaScript("(function(){var a=document.querySelector('[data-sheet=mandar]');if(a){a.click()}else{location.href='/capturar'}})()",
                               completionHandler: nil)
    }

    @objc func irDesdeMenu(_ i: NSMenuItem) { if let r = i.representedObject as? String { ir(r) } }

    /// A page of Hunter by its path, on the same server the entry link came from.
    func ir(_ ruta: String) {
        guard let base = inicio, mostrando == nil, let u = URL(string: ruta, relativeTo: base)?.absoluteURL else { return }
        web.load(URLRequest(url: u))
    }

    // MARK: Edición

    /// WKWebView has no find bar on macOS: the text is asked for, WebKit finds and selects it, and ⌘G goes on to the next.
    @objc func buscar() {
        guard let texto = pedirBusqueda(ultimaBusqueda), !texto.isEmpty else { return }
        ultimaBusqueda = texto
        encontrar()
    }

    @objc func buscarSiguiente() {
        if ultimaBusqueda.isEmpty { buscar() } else { encontrar() }
    }

    func encontrar() {
        let configuracion = WKFindConfiguration()
        configuracion.wraps = true
        let texto = ultimaBusqueda
        web.find(texto, configuration: configuracion) { [weak self] r in
            if !r.matchFound { self?.avisar("No encontré «\(texto)» en esta página.") }
        }
    }

    // MARK: Ver

    func ponerTamano(_ z: CGFloat) {
        web.pageZoom = z
        ajustes.set(Double(z), forKey: "zoom")
    }
    @objc func tamanoReal() { ponerTamano(1) }
    @objc func acercar() { if let z = Ventana.pasos.first(where: { $0 > web.pageZoom + 0.001 }) { ponerTamano(z) } }
    @objc func alejar() { if let z = Ventana.pasos.last(where: { $0 < web.pageZoom - 0.001 }) { ponerTamano(z) } }

    @objc func pantallaCompleta() { window.toggleFullScreen(nil) }

    // MARK: Ayuda

    @objc func abrirGuia() { if let u = URL(string: Ventana.guia) { abrirExterno(u) } }

    // MARK: aviso diario

    /// A tap on the daily notice: Hunter opens on Decidir, now or once its first page has loaded.
    func recibirAviso(_ info: [AnyHashable: Any]) {
        guard info[Aviso.clave] as? String == Aviso.destino else { return }
        window?.makeKeyAndOrderFront(nil)
        if inicio != nil, mostrando == nil { ir(Aviso.destino) } else { irAlCargar = Aviso.destino }
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse, withCompletionHandler h: @escaping () -> Void) {
        recibirAviso(r.notification.request.content.userInfo)
        h()
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification,
                                withCompletionHandler h: @escaping (UNNotificationPresentationOptions) -> Void) {
        h([.banner, .sound])
    }
}
