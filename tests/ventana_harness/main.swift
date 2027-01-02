// Test harness for tooling/ventana: runs the real Ventana class (real WKWebView, menu, window)
// with the parts that touch the person's Mac replaced by recorders, and drives it from inside
// the process, so no Accessibility or Screen Recording permission and no human click is needed.
//
//   harness <escenario> <servidor> <carpeta> [plazo] [nombre]   (nombre: only for "foto", the picture's file name)
//
// Prints one JSON object on stdout when the scenario ends (or the app quits itself).
import AppKit
import ObjectiveC
import PDFKit
import Vision
import WebKit

let args = CommandLine.arguments
let escenario = args[1]
let carpeta = URL(fileURLWithPath: args[3])
var registro: [String: Any] = ["externos": [String](), "fallos": [String](), "avisos": [String]()]
// This process's requests to become the active app, the one that gets what the person types: this must stay 0.
var pedidosDeFoco = 0

// Windows of this process shown inside a display now: the test window is placed off every display, so this must stay 0.
// (The window server lists a window ordered in off every display as on screen, so the frame is what is checked.)
func ventanasEnPantalla() -> Int {
    NSApp.windows.filter { ventana in ventana.isVisible && NSScreen.screens.contains { $0.frame.intersects(ventana.frame) } }.count
}
func imprimirYSalir(_ code: Int32 = 0) -> Never {
    printRecord()
    exit(code)
}
func printRecord() {
    registro["escenario"] = escenario
    registro["enPantalla"] = ventanasEnPantalla()
    registro["pidioFoco"] = pedidosDeFoco
    let d = try! JSONSerialization.data(withJSONObject: registro, options: [.sortedKeys])
    FileHandle.standardOutput.write(d + Data("\n".utf8))
}
// A scenario that quits prints its record first, then these wall-clock lines: when the quit was asked for, and when the
// app ended (willTerminate). The test compares them with what happened meanwhile, on the server's clock too.
func markQuit() {
    NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: nil) { _ in
        FileHandle.standardOutput.write(Data("{\"ended\": \(Date().timeIntervalSince1970)}\n".utf8))
    }
    FileHandle.standardOutput.write(Data("{\"asked\": \(Date().timeIntervalSince1970)}\n".utf8))
}
func anotar(_ k: String, _ v: String) { registro[k, default: [String]()] = ((registro[k] as? [String]) ?? []) + [v] }

let t0 = Date()  // fallback origin when the app did not record its launch
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let v = Ventana(servidor: URL(fileURLWithPath: args[2]), plazoEntrada: args.count > 4 ? Double(args[4])! : 20)
// The test window never takes the keyboard of whoever is using this Mac: what they type into their own app would land
// here instead (Delete goes back a page) and change what the scenario sees.
v.traerAlFrente = {}
v.abrirExterno = { anotar("externos", $0.absoluteString) }
v.iniciarAccesoDeGoogle = { url, _ in anotar("accesosDeGoogle", url.absoluteString) }
v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); let u = carpeta.appendingPathComponent("guardado.pdf"); return (u, Ventana.identidad(u)) }
v.elegirArchivos = { _ in anotar("pidioArchivo", "si"); return [carpeta.appendingPathComponent("importar.csv")] }
if escenario.hasPrefix("datos-") {
    // «Exportar mis datos»: the first folder offered is an iCloud one in "datos-icloud"; the person then picks another.
    var intentos = 0
    v.elegirDestino = { nombre in
        anotar("pidioGuardar", nombre); intentos += 1
        let dir = carpeta.appendingPathComponent(escenario == "datos-icloud" && intentos == 1 ? "icloud" : "fuera")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let u = dir.appendingPathComponent(nombre)
        return (u, Ventana.identidad(u))
    }
    v.enICloud = { $0.lastPathComponent == "icloud" }
    v.elegirOtraCarpeta = { anotar("avisoICloud", $0.lastPathComponent); return true }
}
if escenario == "carpeta-con-enlace" {
    v.elegirArchivos = { _ in anotar("pidioArchivo", "si"); return [carpeta.appendingPathComponent("elegida")] }
}
v.alFallar = { anotar("fallos", $0) }
v.avisar = { anotar("avisos", $0) }
// Text size and the Cmd+Q note live in a private defaults domain of this scenario's folder, never the person's:
// the "-guardado" scenarios read what the same folder's earlier run left (a second launch of the app).
let dominio = "hunter-harness-" + carpeta.lastPathComponent
if !escenario.hasSuffix("-guardado") { UserDefaults().removePersistentDomain(forName: dominio) }
v.ajustes = UserDefaults(suiteName: dominio)!
v.notaDeSalida = { anotar("notasDeSalida", $0) }
v.abrirArchivo = { anotar("archivos", $0.path) }
v.mostrarAcerca = { anotar("acerca", "si") }
v.confirmarApagar = { anotar("confirmo", "si"); return true }
// Ventana restores the frame autosaved by an earlier run; a run starts from the off-screen place every time.
UserDefaults.standard.removeObject(forKey: "NSWindow Frame Hunter")
app.delegate = v
// The window lives off every display, as tooling/ventana/Pdf.swift prints: Ventana shows it during its launch,
// and this moves it in that same callback, before the screen is updated. WebKit still lays out and paints a
// window placed like this, so the pages load and the pictures are drawn.
let fueraDePantalla = NSPoint(x: -4000, y: -4000)
// AppKit moves a titled window that is ordered in off every display until its title bar shows again, so a sliver of it
// would stay on screen. The harness's windows keep the place they are given: this replaces that one method, for this process only.
extension NSWindow {
    @objc(harnessConstrainFrameRect:toScreen:) func harnessConstrainFrameRect(_ marco: NSRect, toScreen pantalla: NSScreen?) -> NSRect { marco }
}
method_exchangeImplementations(
    class_getInstanceMethod(NSWindow.self, #selector(NSWindow.constrainFrameRect(_:to:)))!,
    class_getInstanceMethod(NSWindow.self, #selector(NSWindow.harnessConstrainFrameRect(_:toScreen:)))!)
// Counted, then passed on to AppKit unchanged: whatever asks, Ventana or a scenario, is seen.
extension NSApplication {
    @objc(harnessActivateIgnoringOtherApps:) func harnessActivate(ignoringOtherApps otras: Bool) {
        pedidosDeFoco += 1
        harnessActivate(ignoringOtherApps: otras)  // after the exchange, this name runs AppKit's own method
    }
}
method_exchangeImplementations(
    class_getInstanceMethod(NSApplication.self, #selector(NSApplication.activate(ignoringOtherApps:)))!,
    class_getInstanceMethod(NSApplication.self, #selector(NSApplication.harnessActivate(ignoringOtherApps:)))!)
NotificationCenter.default.addObserver(forName: NSApplication.didFinishLaunchingNotification, object: nil, queue: nil) { _ in
    v.window.setFrameOrigin(fueraDePantalla)
}

@MainActor func js(_ s: String) async -> String {
    await withCheckedContinuation { c in
        v.web.evaluateJavaScript(s) { r, _ in c.resume(returning: "\(r ?? "")") }
    }
}
@MainActor func esperar(_ segundos: Double = 10, cada: UInt64 = 100_000_000, _ cond: () async -> Bool) async -> Bool {
    let fin = Date().addingTimeInterval(segundos)
    while Date() < fin { if await cond() { return true }; try? await Task.sleep(nanoseconds: cada) }
    return false
}
/// Mis portales' status line once an operation has answered: not empty, not a line still ending in «…», and not the line of the operation before.
@MainActor func esperarEstadoDefinitivo(antes: String = "") async -> Bool {
    await esperar(20) {
        let estado = await js("document.querySelector('[data-portal-estado]').textContent")
        return !estado.isEmpty && !estado.hasSuffix("…") && estado != antes
    }
}
@MainActor func elementos() -> [NSMenuItem] { NSApp.mainMenu!.items.flatMap { $0.submenu?.items ?? [] } }
@MainActor func tecla(_ c: String, _ code: UInt16, _ mod: NSEvent.ModifierFlags = .command) -> Bool {
    let e = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: mod, timestamp: 0,
                             windowNumber: v.window?.windowNumber ?? 0, context: nil, characters: c,
                             charactersIgnoringModifiers: c, isARepeat: false, keyCode: code)!
    if v.window?.isKeyWindow == false, c == "w" {
        // No user has activated this app, so a menu command finds no key window to act on:
        // send the menu item's own action to the window instead of dropping it.
        let item = elementos().first { $0.keyEquivalent == c }!
        return NSApp.sendAction(item.action!, to: v.window, from: item)
    }
    return NSApp.mainMenu!.performKeyEquivalent(with: e)
}
@MainActor func orden(_ titulo: String) -> NSMenuItem { elementos().first { $0.title == titulo }! }
@MainActor func pulsarOrden(_ titulo: String) -> Bool {
    let i = orden(titulo)
    return NSApp.sendAction(i.action!, to: i.target, from: i)
}
@MainActor func titulo() async -> String { await js("document.title") }
@MainActor func rutaActual() -> String { v.web.url?.path ?? "" }
@MainActor func cargada(_ titulo: String) async -> Bool { await esperar { await js("document.title") == titulo } }
func vistaConIdentificador(_ root: NSView?, _ id: String) -> NSView? {
    guard let root else { return nil }
    if root.identifier?.rawValue == id { return root }
    for sub in root.subviews { if let v = vistaConIdentificador(sub, id) { return v } }
    return nil
}


// The title bar's update control (ControlDeVersion.swift): the harness plays the part of Sparkle's delegate, so every
// state is reached through the same AvisoDeVersion calls Actualizador makes, and the control is read as the window draws it.
nonisolated(unsafe) var canalDeLaPersona = ""
nonisolated(unsafe) var busquedas = 0
@MainActor func brilloEnClaro(_ c: NSColor?) -> Double {
    var r = -1.0
    NSAppearance(named: .aqua)!.performAsCurrentDrawingAppearance { r = Double(c?.usingColorSpace(.sRGB)?.brightnessComponent ?? -1) }
    return r
}
@MainActor func leerControl() -> [String: Any] {
    let b = v.botonDeVersion!, i = v.itemDeVersion!
    return ["titulo": b.attributedTitle.string, "activo": b.isEnabled, "itemActivo": i.isEnabled, "ayuda": b.toolTip ?? "",
            "voz": b.accessibilityLabel() ?? "", "suave": b.suave, "lleno": b.lleno, "flecha": b.image != nil,
            "ancho": Int(b.fittingSize.width), "alto": Int(b.fittingSize.height),
            // The last character belongs to the channel tag when there is one: its colour as light mode draws it.
            "brilloDelFinalEnClaro": brilloEnClaro(b.attributedTitle.attribute(.foregroundColor, at: max(b.attributedTitle.length - 1, 0), effectiveRange: nil) as? NSColor)]
}
@MainActor func pulsarControl() { let b = v.botonDeVersion!; _ = NSApp.sendAction(b.action!, to: b.target, from: b) }
@MainActor func fotoDeVentana(_ sufijo: String) async {
    guard args.count > 5 else { return }
    // The offscreen draw paints the title bar in dark unless the window says light, so the proof shows light mode.
    v.window.appearance = NSAppearance(named: .aqua)
    v.window.alphaValue = 1
    v.window.makeKeyAndOrderFront(nil)
    try? await Task.sleep(nanoseconds: 800_000_000)
    let marco = v.window.contentView!.superview!
    let rep = marco.bitmapImageRepForCachingDisplay(in: marco.bounds)!
    marco.cacheDisplay(in: marco.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent(args[5] + "-" + sufijo + ".png"))
}

/// The form window opened by «Llenar en Hunter»: its page world (or `mundo`), evaluated as a string.
@MainActor func jsF(_ s: String, mundo: WKContentWorld = .page) async -> String {
    guard let f = v.formularios.last else { return "sin-ventana" }
    return await withCheckedContinuation { c in
        f.web.evaluateJavaScript(s, in: nil, in: mundo) { r in
            if case .success(let valor) = r { c.resume(returning: "\(valor)") } else { c.resume(returning: "error") }
        }
    }
}
/// Stands between a form window's web view and the window for the open panel only: every panel WebKit asks for, and what
/// answered it, is recorded; anything else WebKit asks goes to the window itself.
final class EspiaDelPanel: NSObject, WKUIDelegate {
    let real: VentanaFormulario
    init(_ real: VentanaFormulario) { self.real = real }
    override func responds(to s: Selector!) -> Bool { super.responds(to: s) || real.responds(to: s) }
    override func forwardingTarget(for s: Selector!) -> Any? { real.responds(to: s) ? real : nil }
    func webView(_ w: WKWebView, runOpenPanelWith o: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        real.webView(w, runOpenPanelWith: o, initiatedByFrame: f) { urls in
            anotar("paneles", urls.map { $0.map(\.lastPathComponent).joined(separator: ",") } ?? "ninguno")
            completionHandler(urls)
        }
    }
}
var espia: EspiaDelPanel?

/// What WebKit paints in a file field, as macOS's own text recognition reads it from a picture of the field. The pictures
/// stay in the scenario's folder: the whole page (pagina-cv.png) and the field (campo-cv.png).
@MainActor func textoDelCampo(_ f: VentanaFormulario, _ id: String) async -> String {
    let caja = await jsF("JSON.stringify((r => [r.x, r.y, r.width, r.height])(document.getElementById('\(id)').getBoundingClientRect()))")
    guard let n = (try? JSONSerialization.jsonObject(with: Data(caja.utf8))) as? [Double], n.count == 4 else { return "sin-campo" }
    try? await Task.sleep(nanoseconds: 800_000_000)
    // WebKit's own snapshot, not the window's cacheDisplay: an off-screen window caches its frame without the page.
    // Twice the size, since small type reads better.
    let ajuste = WKSnapshotConfiguration()
    ajuste.snapshotWidth = NSNumber(value: Double(f.web.bounds.width) * 2)
    let foto: NSImage? = await withCheckedContinuation { c in f.web.takeSnapshot(with: ajuste) { i, _ in c.resume(returning: i) } }
    guard let imagen = foto?.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return "sin-foto" }
    try? NSBitmapImageRep(cgImage: imagen).representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent("pagina-cv.png"))
    let escala = Double(imagen.width) / Double(f.web.bounds.width)
    // 10 px around the box: the fill's outline reaches 5 px past it (form.js).
    guard let campo = imagen.cropping(to: CGRect(x: (n[0] - 10) * escala, y: (n[1] - 10) * escala,
                                                 width: (n[2] + 20) * escala, height: (n[3] + 20) * escala)) else { return "sin-recorte" }
    try? NSBitmapImageRep(cgImage: campo).representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent("campo-cv.png"))
    let lectura = VNRecognizeTextRequest()
    lectura.recognitionLevel = .accurate
    lectura.usesLanguageCorrection = false
    try? VNImageRequestHandler(cgImage: campo).perform([lectura])
    return (lectura.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: " ")
}
/// Each entry under a form window's folder of copies with its permissions, the folder itself first; each hand-off's own
/// folder has a random name, shown as *.
func copiasEn(_ raiz: URL?) -> [String] {
    let fm = FileManager.default
    guard let raiz = raiz, fm.fileExists(atPath: raiz.path) else { return [] }
    func modo(_ ruta: String) -> String { String(((try? fm.attributesOfItem(atPath: ruta))?[.posixPermissions] as? Int) ?? 0, radix: 8) }
    let dentro = (fm.enumerator(atPath: raiz.path)?.allObjects as? [String] ?? []).sorted()
    return [". " + modo(raiz.path)] + dentro.map { ruta in
        (["*"] + ruta.split(separator: "/").dropFirst().map(String.init)).joined(separator: "/") + " " + modo(raiz.appendingPathComponent(ruta).path)
    }
}

let valoresDelFormulario = "JSON.stringify(Object.fromEntries([...document.querySelectorAll('input:not([type=file]):not([type=radio]):not([type=checkbox]), textarea')].map(e => [e.name || e.id, e.value])))"
let ofertaEstable = OfertaDeVersion(version: "1.5", mostrada: "1.5", canal: "")
let ofertaDePrueba = OfertaDeVersion(version: "1.6.prueba.1", mostrada: "1.6-prueba.1", canal: "prueba")

@MainActor func correrEscenario() async {
    if escenario.hasPrefix("version") {
        // What Actualizador.buscar does with the control; its session guard is tested with the real Sparkle (tests/test_canal_sparkle.py).
        v.buscarActualizacion = { busquedas += 1; anotar("busquedas", "si"); v.aviso!.empezarBusqueda() }
        v.instalarControlDeVersion(instalada: ["version-anterior-guardado": "1.5", "version-igual-guardado": "1.6-prueba.1", "version-superada-guardado": "1.6"][escenario] ?? "1.4", canal: { canalDeLaPersona })
    }
    switch escenario {
    case "enlaces":
        registro["cargo"] = await cargada("Inicio")
        for id in ["ext", "ext2", "nav", "mail", "script", "interno"] {
            _ = await js("document.getElementById('\(id)').click()")
            try? await Task.sleep(nanoseconds: 700_000_000)
        }
        registro["urlTrasInterno"] = v.web.url?.path ?? ""
        registro["tituloTrasInterno"] = await js("document.title")
        // «Conectar Gmail», as Fuentes and the reconnect notice draw it: the server answers with Google's sign-in.
        _ = await js("var a = document.createElement('a'); a.href = '/gmail/conectar'; document.body.appendChild(a); a.click()")
        _ = await esperar { !((registro["accesosDeGoogle"] as? [String]) ?? []).isEmpty }
        try? await Task.sleep(nanoseconds: 700_000_000)
        registro["urlTrasGmail"] = v.web.url?.path ?? ""
        imprimirYSalir()
    case "flechas":
        // The title-bar buttons through the real toolbar: pressed with the item's own action, as a click would.
        func pulsar(_ i: NSToolbarItem?) { _ = NSApp.sendAction(i!.action!, to: i!.target, from: i) }
        func estado() -> String { "\(v.botonAtras!.isEnabled ? "1" : "0")\(v.botonAdelante!.isEnabled ? "1" : "0")" }
        registro["cargo"] = await cargada("Inicio")
        registro["alAbrir"] = estado()
        @MainActor func teclasVer() -> [String] {
            let items = NSApp.mainMenu!.items.flatMap { $0.submenu?.items ?? [] }
            return [#selector(Ventana.atras), #selector(Ventana.adelante)].map { a in items.first { $0.action == a }!.keyEquivalent }
        }
        @MainActor func ayudas() -> [String] { [v.botonAtras!.toolTip ?? "", v.botonAdelante!.toolTip ?? ""] }
        @MainActor func copiadas() -> Bool { ayudas() == zip(["Atrás", "Adelante"], teclasVer()).map { "\($0) (⌘\($1.uppercased()))" } }
        // This scenario adds no activation of its own; the hints are refreshed when the menu's keys change.
        // The keys are read again on every poll because the menu localizes them after launch.
        _ = await esperar(3) { copiadas() }
        registro["ayudas"] = ayudas()
        registro["menuTeclas"] = teclasVer()
        registro["enBarra"] = (v.window.toolbar?.items.map { $0.itemIdentifier.rawValue } ?? [])
        _ = await js("document.getElementById('interno').click()")
        registro["fueASegunda"] = await cargada("Segunda")
        registro["trasNavegar"] = await esperar { estado() == "10" } ? "10" : estado()
        pulsar(v.botonAtras)
        registro["volvio"] = await cargada("Inicio")
        registro["trasAtras"] = await esperar { estado() == "01" } ? "01" : estado()
        pulsar(v.botonAdelante)
        registro["avanzo"] = await cargada("Segunda")
        registro["trasAdelante"] = await esperar { estado() == "10" } ? "10" : estado()
        imprimirYSalir()
    case "atajos":
        // The Ver menu's own key equivalents, and the swipe gesture's switch.
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('interno').click()")
        registro["fueASegunda"] = await cargada("Segunda")
        // No user has activated this app, so a key equivalent finds no active menu: press the Ver item itself.
        // AppKit reports its keys for these two items as "{" and "}", so the item is found by what it does.
        @MainActor func menuVer(_ accion: Selector) -> Bool {
            let item = NSApp.mainMenu!.items.flatMap { $0.submenu?.items ?? [] }.first { $0.action == accion }!
            return NSApp.sendAction(item.action!, to: item.target, from: item)
        }
        registro["menuAtras"] = menuVer(#selector(Ventana.atras))
        registro["volvio"] = await cargada("Inicio")
        registro["menuAdelante"] = menuVer(#selector(Ventana.adelante))
        registro["avanzo"] = await cargada("Segunda")
        registro["gesto"] = v.web.allowsBackForwardNavigationGestures
        imprimirYSalir()
    case "foto":
        // Draws the real window, title bar included, into <carpeta>/<nombre>.png (args[5]).
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('interno').click()")
        registro["fueASegunda"] = await cargada("Segunda")
        v.window.alphaValue = 1
        v.window.makeKeyAndOrderFront(nil)
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        let marco = v.window.contentView!.superview!
        let rep = marco.bitmapImageRepForCachingDisplay(in: marco.bounds)!
        marco.cacheDisplay(in: marco.bounds, to: rep)
        try? rep.representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent(args[5] + ".png"))
        registro["foto"] = "\(rep.pixelsWide)x\(rep.pixelsHigh)"
        imprimirYSalir()
    case "marco":
        // The real window over a Hunter page: its chrome, the root class its user script adds, the sidebar's top
        // padding under the title strip and the top drag view. Draws the window in light and dark when `nombre` is given.
        registro["cargo"] = await esperar(30) { rutaActual() == "/" }
        _ = await esperar(15) { await js("document.querySelector('nav.side') ? 'si' : 'no'") == "si" }
        _ = await js("document.fonts.ready.then(() => true)")
        // The same outer frame as before the title bar went away: what a Mac that already has Hunter's frame saved sees.
        if args.count > 5 { v.window.setFrame(NSRect(x: v.window.frame.origin.x, y: v.window.frame.origin.y, width: 1280, height: 848), display: true) }
        try? await Task.sleep(nanoseconds: 500_000_000)
        let mascara = v.window.styleMask
        registro["ventana"] = [
            "fullSize": mascara.contains(.fullSizeContentView),
            "transparente": v.window.titlebarAppearsTransparent,
            "tituloOculto": v.window.titleVisibility == .hidden,
            "titulo": v.window.title,
        ] as [String: Any]
        registro["claseRaiz"] = await js("document.documentElement.className")
        // The title strip's real height (window buttons, arrows, title, update control) against where the page's
        // own frame starts, wide and narrow: the page must leave the whole strip free.
        registro["franjaDeLaVentana"] = Double(v.window.frame.height) - Double(v.window.contentLayoutRect.height)
        let arranque = "(() => { const e = document.querySelector('nav.side, .topbar'); const c = e ? getComputedStyle(e).display : 'none'; return JSON.stringify({ app: Math.round(document.querySelector('.app').getBoundingClientRect().top), lateral: Math.round(document.querySelector('nav.side').getBoundingClientRect().top), barra: Math.round(document.querySelector('.topbar').getBoundingClientRect().top), barraVisible: getComputedStyle(document.querySelector('.topbar')).display != 'none', lateralVisible: getComputedStyle(document.querySelector('nav.side')).display != 'none', desplazado: Math.round(document.querySelector('main').getBoundingClientRect().top) }); })()"
        registro["arranqueAncho"] = await js(arranque)
        let lateral = "getComputedStyle(document.querySelector('nav.side')).paddingTop"
        registro["lateralConClase"] = await js("(() => { const h = document.documentElement; const tenía = h.classList.contains('ventana'); h.classList.add('ventana'); const p = \(lateral); if (!tenía) h.classList.remove('ventana'); return p; })()")
        registro["lateralSinClase"] = await js("(() => { const h = document.documentElement; const tenía = h.classList.contains('ventana'); h.classList.remove('ventana'); const p = \(lateral); if (tenía) h.classList.add('ventana'); return p; })()")
        if let content = v.window.contentView, let arrastre = vistaConIdentificador(content, "arrastre") {
            let flip = content.isFlipped
            let yArriba = flip ? 10.0 : Double(content.bounds.height) - 10
            let yAbajo = flip ? Double(content.bounds.height) - 80 : 80.0
            let arriba = content.hitTest(NSPoint(x: 100, y: yArriba))
            let abajo = content.hitTest(NSPoint(x: 100, y: yAbajo))
            registro["arrastre"] = [
                "alto": Double(arrastre.frame.height),
                "ancho": Double(arrastre.frame.width),
                "anchoContenido": Double(content.bounds.width),
                "arriba": arriba === arrastre,
                "abajoEsWeb": abajo === v.web || abajo?.isDescendant(of: v.web) == true,
            ] as [String: Any]
        } else {
            registro["arrastre"] = "sin-vista"
        }
        @MainActor func fotoMarco(_ sufijo: String) async {
            guard args.count > 5 else { return }
            v.window.alphaValue = 1
            v.window.makeKeyAndOrderFront(nil)
            try? await Task.sleep(nanoseconds: 400_000_000)
            let marco = v.window.contentView!.superview!
            let rep = marco.bitmapImageRepForCachingDisplay(in: marco.bounds)!
            marco.cacheDisplay(in: marco.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent(args[5] + "-" + sufijo + ".png"))
            registro["foto" + sufijo] = "\(rep.pixelsWide)x\(rep.pixelsHigh)"
        }
        @MainActor func temaMarco(_ nombre: NSAppearance.Name, _ oscuro: String, _ sufijo: String) async {
            v.window.appearance = NSAppearance(named: nombre)
            guard args.count > 5 else { return }
            // Reload with the appearance already set: the offscreen picture paints every layer in the right theme.
            _ = await js("window.__recarga = 1")
            v.web.reload()
            _ = await esperar(10) {
                if await js("typeof window.__recarga") != "undefined" { return false }
                if await js("document.readyState") != "complete" { return false }
                return await js("document.querySelector('nav.side') ? 'si' : 'no'") == "si"
            }
            _ = await esperar(5) { await js("String(matchMedia('(prefers-color-scheme: dark)').matches)") == oscuro }
            _ = await js("document.fonts.ready.then(() => true)")
            try? await Task.sleep(nanoseconds: 800_000_000)
            await fotoMarco(sufijo)
        }
        await temaMarco(.aqua, "false", "claro")
        await temaMarco(.darkAqua, "true", "oscuro")
        // Below 760 points the sidebar gives way to the top bar, which has to start under the strip too.
        v.window.setContentSize(NSSize(width: 700, height: 700))
        _ = await esperar(10) { await js("String(innerWidth)") == "700" }
        try? await Task.sleep(nanoseconds: 500_000_000)
        registro["arranqueAngosto"] = await js(arranque)
        registro["franjaAngosta"] = Double(v.window.frame.height) - Double(v.window.contentLayoutRect.height)
        await temaMarco(.aqua, "false", "angosto-claro")
        await temaMarco(.darkAqua, "true", "angosto-oscuro")
        imprimirYSalir()
    case "canal":
        // Ajustes of the real server: draws «Canal de versiones» (<carpeta>/<nombre>-antes.png), chooses Prueba and
        // saves by clicking the page's elements (dispatched from the page, not native mouse events), then draws the page the save lands on (<nombre>-despues.png).
        registro["cargo"] = await esperar(30) { rutaActual() == "/" }
        // ⌘, is the window's own command for Ajustes; it waits until the opening overlay is gone, so it is pressed until it lands.
        _ = await esperar(30) { _ = tecla(",", 43); try? await Task.sleep(nanoseconds: 500_000_000); return rutaActual() == "/ajustes" }
        registro["enAjustes"] = await esperar(30) { await js("document.querySelector('#canal-versiones') ? 'si' : 'no'") == "si" }
        registro["rutaAjustes"] = rutaActual()
        let medir = "JSON.stringify([...document.querySelectorAll('#canal-versiones label')].map(l => { const r = l.getBoundingClientRect(); return [l.textContent.trim(), Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)] }))"
        func foto(_ sufijo: String) async {
            v.window.alphaValue = 1
            v.window.makeKeyAndOrderFront(nil)
            _ = await js("document.querySelector('#canal-versiones').scrollIntoView({block: 'center'})")
            try? await Task.sleep(nanoseconds: 1_000_000_000)
            let marco = v.window.contentView!.superview!
            let rep = marco.bitmapImageRepForCachingDisplay(in: marco.bounds)!
            marco.cacheDisplay(in: marco.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])!.write(to: carpeta.appendingPathComponent(args[5] + "-" + sufijo + ".png"))
        }
        registro["marcado"] = await js("document.querySelector('#canal-versiones input:checked').value")
        registro["cajas"] = await js(medir)
        await foto("antes")
        _ = await js("document.querySelector('#canal-versiones input[value=prueba]').click()")
        _ = await js("document.querySelector('#canal-versiones button').click()")
        _ = await esperar(15) { await js("document.querySelector('.flash, [role=status]') ? 'true' : 'false'") == "true" }
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        registro["marcadoDespues"] = await js("document.querySelector('#canal-versiones input:checked').value")
        registro["rutaDespues"] = rutaActual()
        await foto("despues")
        imprimirYSalir()
    case "descarga":
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('adj').click()")
        registro["guardo"] = await esperar { FileManager.default.fileExists(atPath: carpeta.appendingPathComponent("guardado.pdf").path)
            && ((try? Data(contentsOf: carpeta.appendingPathComponent("guardado.pdf"))) ?? Data()) != Data("viejo".utf8) }
        registro["contenido"] = (try? String(contentsOf: carpeta.appendingPathComponent("guardado.pdf"))) ?? ""
        registro["siguePagina"] = await js("document.title")
        registro["restos"] = ((try? FileManager.default.contentsOfDirectory(atPath: carpeta.path)) ?? []).filter { $0.contains(".hunter-") }
        imprimirYSalir()
    case "descarga-aparece", "descarga-sustituido":
        // The save panel showed nothing there ("aparece") or the file the person confirmed replacing ("sustituido");
        // once the slow download has started, another program puts a file at the destination.
        let destino = carpeta.appendingPathComponent("guardado.pdf")
        v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); return (destino, Ventana.identidad(destino)) }
        func restos() -> [String] { ((try? FileManager.default.contentsOfDirectory(atPath: carpeta.path)) ?? []).filter { $0.contains(".hunter-") } }
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('lento').click()")
        registro["habiaParcial"] = await esperar(8) { !restos().isEmpty }
        try? FileManager.default.removeItem(at: destino)
        try? "ajeno".write(to: destino, atomically: true, encoding: .utf8)
        registro["avisaron"] = await esperar(15) { !((registro["avisos"] as? [String]) ?? []).isEmpty }
        registro["contenido"] = (try? String(contentsOf: destino)) ?? ""
        registro["restos"] = restos()
        imprimirYSalir()
    case "descarga-recuperacion":
        // The confirmed file was swapped, so the recovery runs; another program takes the freed
        // temporary name in the middle of it. That file is never deleted.
        let destino = carpeta.appendingPathComponent("guardado.pdf")
        v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); return (destino, Ventana.identidad(destino)) }
        func restos() -> [String] { ((try? FileManager.default.contentsOfDirectory(atPath: carpeta.path)) ?? []).filter { $0.contains(".hunter-") } }
        v.trasReemplazar = { temporal in
            try? "intruso".write(to: temporal, atomically: false, encoding: .utf8)
            registro["temporal"] = temporal.lastPathComponent
        }
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('lento').click()")
        registro["habiaParcial"] = await esperar(8) { !restos().isEmpty }
        try? FileManager.default.removeItem(at: destino)
        try? "ajeno".write(to: destino, atomically: true, encoding: .utf8)
        registro["avisaron"] = await esperar(15) { !((registro["avisos"] as? [String]) ?? []).isEmpty }
        registro["intruso"] = (try? String(contentsOf: carpeta.appendingPathComponent((registro["temporal"] as? String) ?? "-"))) ?? ""
        registro["restos"] = restos()
        imprimirYSalir()
    case "descarga-destino-ocupado":
        // The confirmed file was swapped, so the recovery runs; once our copy stepped aside another
        // program takes the final name before the displaced file is put back. That file is never overwritten.
        let destino = carpeta.appendingPathComponent("guardado.pdf")
        v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); return (destino, Ventana.identidad(destino)) }
        func restos() -> [String] { ((try? FileManager.default.contentsOfDirectory(atPath: carpeta.path)) ?? []).filter { $0.contains(".hunter-") } }
        v.trasApartar = { d in try? "ocupante".write(to: d, atomically: false, encoding: .utf8) }
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('lento').click()")
        registro["habiaParcial"] = await esperar(8) { !restos().isEmpty }
        try? FileManager.default.removeItem(at: destino)
        try? "ajeno".write(to: destino, atomically: true, encoding: .utf8)
        registro["avisaron"] = await esperar(15) { !((registro["avisos"] as? [String]) ?? []).isEmpty }
        registro["contenido"] = (try? String(contentsOf: destino)) ?? ""
        registro["previos"] = restos().filter { $0.contains("hunter-previo-") }.map { (try? String(contentsOf: carpeta.appendingPathComponent($0))) ?? "" }
        imprimirYSalir()
    case "descarga-aparece-antes":
        // A file landed after the panel confirmed (it saw none) and before the download was set up:
        // the confirmation never covered it.
        let destino = carpeta.appendingPathComponent("guardado.pdf")
        try? "ajeno".write(to: destino, atomically: true, encoding: .utf8)
        v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); return (destino, nil) }
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('adj').click()")
        registro["avisaron"] = await esperar(15) { !((registro["avisos"] as? [String]) ?? []).isEmpty }
        registro["contenido"] = (try? String(contentsOf: destino)) ?? ""
        imprimirYSalir()
    case "confirmacion":
        // The real save-panel delegate: a file swapped in between the read before the replace alert
        // and the read after it was never shown to the person, so it is not vouched for.
        let panel = NSSavePanel()
        panel.directoryURL = carpeta
        let f = carpeta.appendingPathComponent("elegido.pdf")
        func confirmar(cambiar: Bool) -> String? {
            let c = Confirmacion()
            _ = c.panel(panel, userEnteredFilename: "elegido.pdf", confirmed: true)
            if cambiar { try? "otro-archivo-distinto".write(to: f, atomically: false, encoding: .utf8) }
            try? c.panel(panel, validate: f)
            return c.visto
        }
        try? "uno".write(to: f, atomically: false, encoding: .utf8)
        registro["estable"] = confirmar(cambiar: false) == Ventana.identidad(f) && Ventana.identidad(f) != nil
        registro["cambiado"] = confirmar(cambiar: true) == nil
        try? FileManager.default.removeItem(at: f)
        let sinPrimeraLectura = Confirmacion()
        try? "x".write(to: f, atomically: false, encoding: .utf8)
        try? sinPrimeraLectura.panel(panel, validate: f)
        registro["sinLectura"] = sinPrimeraLectura.visto == nil
        // A volume without file identifiers: no two reads ever match, with the same time and size.
        let hoy = Date()
        registro["sinIdentificador"] = Ventana.huella(nil, hoy, 5) != Ventana.huella(nil, hoy, 5)
        registro["conIdentificador"] = Ventana.huella("a", hoy, 5) == Ventana.huella("a", hoy, 5)
            && Ventana.huella("a", hoy, 5) != Ventana.huella("b", hoy, 5)
        imprimirYSalir()
    case "descarga-en-curso":
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('lento').click()")
        func restos() -> [String] { ((try? FileManager.default.contentsOfDirectory(atPath: carpeta.path)) ?? []).filter { $0.contains(".hunter-") } }
        registro["habiaParcial"] = await esperar(8) { !restos().isEmpty }
        v.applicationWillTerminate(Notification(name: NSApplication.willTerminateNotification))
        registro["restos"] = restos()
        imprimirYSalir()
    case "datos-icloud", "datos-sin-icloud":
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('datos').click()")
        let nombre = "Hunter-datos-2026-12-10.zip"
        registro["guardoFuera"] = await esperar { FileManager.default.fileExists(atPath: carpeta.appendingPathComponent("fuera").appendingPathComponent(nombre).path) }
        registro["guardoEnICloud"] = FileManager.default.fileExists(atPath: carpeta.appendingPathComponent("icloud").appendingPathComponent(nombre).path)
        imprimirYSalir()
    case "icloud-deteccion":
        // The real detection on folders the test marked (or not) with the file-provider attribute iCloud Drive sets.
        registro["marcada"] = Ventana.carpetaEnICloud(carpeta.appendingPathComponent("marcada"))
        registro["hijoDeMarcada"] = Ventana.carpetaEnICloud(carpeta.appendingPathComponent("marcada/hijo"))
        registro["libre"] = Ventana.carpetaEnICloud(carpeta.appendingPathComponent("libre"))
        imprimirYSalir()
    case "icloud-raiz":
        // iCloud Drive and its app folders carry no attribute: only their path says so. `carpeta` stands for the person's home.
        let raiz = carpeta.appendingPathComponent("Library/Mobile Documents").path
        let en = { (ruta: String) in Ventana.carpetaEnICloud(URL(fileURLWithPath: ruta), raiz: raiz) }
        registro["driveRaiz"] = en(raiz + "/com~apple~CloudDocs")
        registro["driveHijo"] = en(raiz + "/com~apple~CloudDocs/Datos/2026")
        registro["appPages"] = en(raiz + "/com~apple~Pages/Documents")
        registro["parecida"] = en(raiz + "-otra/x")
        registro["libre"] = en(carpeta.appendingPathComponent("Documentos").path)
        imprimirYSalir()
    case "carpeta-con-enlace":
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('f').click()")
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        registro["importo"] = await js("document.getElementById('out').textContent")
        let limpia = carpeta.appendingPathComponent("limpia")
        registro["enlaceEnLimpia"] = Ventana.primerNoRegular(limpia) ?? ""
        registro["enlaceEnElegida"] = Ventana.primerNoRegular(carpeta.appendingPathComponent("elegida")) ?? ""
        imprimirYSalir()
    case "importar":
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('f').click()")
        registro["importo"] = await esperar { await js("document.getElementById('out').textContent") == "importar.csv:a,b" }
        imprimirYSalir()
    case "cerrar":
        registro["cargo"] = await cargada("Inicio")
        v.window.performClose(nil)
        try? await Task.sleep(nanoseconds: 300_000_000)  // let AppKit act on a last window closing
        registro["terminaAlCerrarUltima"] = (v as NSApplicationDelegate).applicationShouldTerminateAfterLastWindowClosed?(NSApp) ?? false
        registro["visibleTrasCerrar"] = v.window.isVisible
        _ = v.applicationShouldHandleReopen(NSApp, hasVisibleWindows: v.window.isVisible)
        registro["visibleTrasDock"] = v.window.isVisible
        v.window.makeKeyAndOrderFront(nil)  // a menu command acts on the key window; a harness without a user has to make it key
        registro["cmdW"] = tecla("w", 13)
        registro["visibleTrasCmdW"] = v.window.isVisible
        imprimirSalida: do {
            registro["cmdQ"] = true
            registro["enPantalla"] = ventanasEnPantalla()
            registro["pidioFoco"] = pedidosDeFoco
            let d = try! JSONSerialization.data(withJSONObject: registro.merging(["escenario": escenario]) { a, _ in a }, options: [.sortedKeys])
            FileHandle.standardOutput.write(d + Data("\n".utf8))
            _ = tecla("q", 12)  // Cmd+Q through the real menu: terminate -> applicationWillTerminate
        }
    case "sin-enlace":
        _ = await esperar(15) { !((registro["fallos"] as? [String]) ?? []).isEmpty }
        imprimirYSalir()
    case "reuso":
        registro["cargo"] = await cargada("Inicio")
        try? await Task.sleep(nanoseconds: 1_500_000_000)  // the launcher already ended
        registro["tituloDespues"] = await js("document.title")
        imprimirYSalir()
    case "apertura":
        // The launcher gives no link yet: what the person sees meanwhile, how soon, and in both appearances.
        let textos = "Abriendo Hunter…"
        registro["aparecio"] = await esperar(5, cada: 10_000_000) { await titulo() == textos }
        registro["segundos"] = (v.primerPedido ?? Date()).timeIntervalSince(v.lanzado ?? t0)
        // CPU spent from the end of launch to the request: the same work on a Mac busy with other jobs stretches the wall clock, not this.
        registro["cpu"] = (v.cpuAlPedir ?? -1) - (v.cpuAlLanzar ?? 0)
        registro["segundosPintado"] = (v.primerPintado ?? Date()).timeIntervalSince(v.lanzado ?? t0)
        registro["cuerpo"] = await js("document.body.innerText")
        // In one appearance: the page's painted background, the value of every color its :root declares, and the window's own background.
        @MainActor func aspecto(_ nombre: NSAppearance.Name, _ sufijo: String) async {
            v.window.appearance = NSAppearance(named: nombre)
            // The web view follows its window's appearance after a moment.
            let oscuro = nombre == .darkAqua ? "true" : "false"
            _ = await esperar(3) { await js("String(matchMedia('(prefers-color-scheme: dark)').matches)") == oscuro }
            registro["fondo" + sufijo] = await js("getComputedStyle(document.body).backgroundColor")
            registro["colores" + sufijo] = await js("""
                JSON.stringify(Object.fromEntries(Array.from(document.styleSheets[0].cssRules)
                  .filter(r => r.selectorText === ':root').flatMap(r => Array.from(r.style))
                  .map(n => [n, getComputedStyle(document.documentElement).getPropertyValue(n).trim()])))
                """)
            NSAppearance.current = v.window.effectiveAppearance
            registro["ventana" + sufijo] = v.window.backgroundColor.usingColorSpace(.sRGB).map { "\(Int(round($0.redComponent * 255))),\(Int(round($0.greenComponent * 255))),\(Int(round($0.blueComponent * 255)))" } ?? ""
        }
        await aspecto(.aqua, "Claro")
        await aspecto(.darkAqua, "Oscuro")
        registro["ajustesActivo"] = v.validateMenuItem(orden("Ajustes…"))
        registro["registroActivo"] = v.validateMenuItem(orden("Ver el registro"))
        imprimirYSalir()
    case "fallo":
        // The launcher fails the first time (no marker yet) and the second succeeds: Reintentar, in the same window.
        _ = await esperar(15) { await titulo() == "No se pudo abrir Hunter" }
        registro["titulo"] = await titulo()
        registro["cuerpo"] = await js("document.body.innerText")
        registro["botones"] = await js("Array.from(document.querySelectorAll('button')).map(b => b.textContent).join('|')")
        _ = await js("document.querySelectorAll('button')[1].click()")  // Ver el registro
        _ = await esperar(3) { !((registro["archivos"] as? [String]) ?? []).isEmpty }
        try? "".write(to: carpeta.appendingPathComponent("segunda-vez"), atomically: true, encoding: .utf8)
        _ = await js("document.querySelectorAll('button')[0].click()")  // Reintentar
        registro["reabrio"] = await cargada("Inicio")
        imprimirYSalir()
    case "apagado":
        // Apagar through the page's own button, then through the menu: both reach the server's route, and the
        // window says it is off and offers to start it again. The launcher it started is still running at the end.
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('apagar').click()")
        registro["apagoPagina"] = await esperar { await titulo() == "Hunter está apagado" }
        registro["cuerpoApagado"] = await js("document.body.innerText")
        registro["botonApagado"] = await js("Array.from(document.querySelectorAll('button')).map(b => b.textContent).join('|')")
        registro["menuApagarActivo"] = v.validateMenuItem(orden("Apagar Hunter"))
        _ = await js("document.querySelector('button').click()")  // Encender de nuevo
        registro["reencendio"] = await cargada("Inicio")
        registro["menuApagarActivoDespues"] = v.validateMenuItem(orden("Apagar Hunter"))
        registro["menu"] = pulsarOrden("Apagar Hunter")
        registro["apagoMenu"] = await esperar { await titulo() == "Hunter está apagado" }
        // A Hunter page can never press the state pages' buttons.
        _ = await js("document.querySelector('button').click()")
        _ = await esperar(5) { await titulo() == "Inicio" }
        let antes = v.intento
        _ = await js("webkit.messageHandlers.hunter.postMessage('reintentar')")
        registro["intentosPorPagina"] = v.intento - antes
        imprimirYSalir()
    case "atras-apagado":
        // Back from «Hunter está apagado» by the title-bar arrow, Ver ▸ Atrás and Delete, pressed even where they are dim;
        // the swipe asks WebKit for the same back item `puede` reads. Then the same from the first page after Encender de nuevo.
        @MainActor func atras() -> [String: Bool] {
            ["flecha": v.botonAtras!.isEnabled, "menu": v.validateMenuItem(orden("Atrás")), "puede": v.web.canGoBack]
        }
        @MainActor func pulsarTodo() {
            _ = NSApp.sendAction(v.botonAtras!.action!, to: v.botonAtras!.target, from: v.botonAtras)
            _ = pulsarOrden("Atrás")
            for tipo in [NSEvent.EventType.keyDown, .keyUp] {
                v.window.sendEvent(NSEvent.keyEvent(with: tipo, location: .zero, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                                    windowNumber: v.window.windowNumber, context: nil, characters: "\u{7F}",
                                                    charactersIgnoringModifiers: "\u{7F}", isARepeat: false, keyCode: 51)!)
            }
        }
        registro["cargo"] = await cargada("Inicio")
        _ = await js("document.getElementById('apagar').click()")
        registro["apago"] = await esperar { await titulo() == "Hunter está apagado" }
        registro["enApagado"] = atras()
        pulsarTodo()
        // WebKit shows its copy of the page before within milliseconds; two seconds without a change is nothing shown.
        registro["dejoApagado"] = await esperar(2) { await titulo() != "Hunter está apagado" }
        registro["botonTrasAtras"] = await js("Array.from(document.querySelectorAll('button')).map(b => b.textContent).join('|')")
        _ = await js("document.querySelector('button').click()")  // Encender de nuevo
        registro["reencendio"] = await cargada("Inicio")
        registro["enInicio"] = atras()
        pulsarTodo()
        registro["dejoInicio"] = await esperar(2) { await titulo() != "Inicio" || v.mostrando != nil }
        imprimirYSalir()
    case "menus":
        // Every command with its shortcut, as the menu bar holds them.
        registro["cargo"] = await cargada("Inicio")
        v.window.makeFirstResponder(v.web)
        // Declared commands carry Ventana.idOrden; AppKit adds items of its own (alternates, window tiling, feedback).
        registro["menus"] = NSApp.mainMenu!.items.map { m in
            [m.submenu!.title] + m.submenu!.items.filter { $0.identifier == Ventana.idOrden }.map { i in
                "\(i.title)|\(i.keyEquivalent)|\(i.keyEquivalent.isEmpty ? 0 : i.keyEquivalentModifierMask.intersection([.command, .shift, .option, .control]).rawValue)"
            }
        }
        // A command the person can see twice in one menu (AppKit's own full-screen item beside ours) is a defect.
        registro["repetidas"] = NSApp.mainMenu!.items.flatMap { m in
            Dictionary(grouping: m.submenu!.items.filter { !$0.isSeparatorItem && !$0.isAlternate && !$0.isHidden }, by: { $0.title })
                .filter { $0.value.count > 1 }.map { "\(m.submenu!.title): \($0.key)" }
        }
        registro["menuVentana"] = NSApp.windowsMenu?.title ?? ""
        registro["menuAyuda"] = NSApp.helpMenu?.title ?? ""
        // Every declared command has something to act on: its own target, or the app, the window or the web view.
        registro["sinDestino"] = elementos().filter { $0.identifier == Ventana.idOrden && $0.target == nil }.filter { i in
            ![NSApp as AnyObject, v.window as AnyObject, v.web as AnyObject].contains { $0.responds(to: i.action!) }
        }.map { $0.title }
        imprimirYSalir()
    case "ir":
        // ⌘1 to ⌘3 through the real key-equivalent path land on the three moments.
        registro["cargo"] = await cargada("Inicio")
        var rutas: [String] = []
        for (c, code) in [("2", UInt16(19)), ("3", 20), ("1", 18)] {
            registro["tecla" + c] = tecla(c, code)
            let ruta = ["1": "/", "2": "/historial", "3": "/biblioteca"][c]!
            _ = await esperar(5) { rutaActual() == ruta }
            rutas.append(rutaActual())
        }
        registro["rutas"] = rutas
        imprimirYSalir()
    case "acciones":
        registro["cargo"] = await cargada("Inicio")
        registro["pulsoAcerca"] = pulsarOrden("Acerca de Hunter")
        registro["pulsoGuia"] = pulsarOrden("Guía de Hunter")
        registro["pulsoRegistro"] = pulsarOrden("Ver el registro")
        _ = await esperar(5) { !((registro["archivos"] as? [String]) ?? []).isEmpty }
        registro["mandar"] = tecla("n", 45)
        registro["hoja"] = await esperar { await titulo() == "Hoja" }
        registro["ajustes"] = tecla(",", 43)
        registro["enAjustes"] = await esperar { await titulo() == "Ajustes" }
        registro["version"] = pulsarOrden("Buscar versión nueva…")
        registro["tituloVersion"] = await esperar { await titulo() == "Versión revisada" }
        registro["guiaUrl"] = Ventana.guia
        imprimirYSalir()
    case "minimo":
        registro["cargo"] = await cargada("Inicio")
        registro["contentMinSize"] = "\(Int(v.window.contentMinSize.width))x\(Int(v.window.contentMinSize.height))"
        // A frame restored from an older run or a smaller screen: setFrame does not check the minimum, the window does.
        v.window.setFrame(NSRect(origin: fueraDePantalla, size: NSSize(width: 100, height: 100)), display: true)
        let c1 = v.window.contentRect(forFrameRect: v.window.frame).size
        registro["frameChico"] = "\(Int(c1.width))x\(Int(c1.height))"
        v.respetarMinimo()
        let c2 = v.window.contentRect(forFrameRect: v.window.frame).size
        registro["trasRespetar"] = "\(Int(c2.width))x\(Int(c2.height))"
        imprimirYSalir()
    case "zoom":
        registro["cargo"] = await cargada("Inicio")
        registro["inicial"] = Double(v.web.pageZoom)
        registro["acercar"] = tecla("+", 24)
        registro["acercar2"] = tecla("+", 24)
        registro["alAcercar"] = Double(v.web.pageZoom)
        registro["guardado"] = v.ajustes.double(forKey: "zoom")
        registro["alejar"] = tecla("-", 27)
        registro["alAlejar"] = Double(v.web.pageZoom)
        registro["real"] = tecla("0", 29)
        registro["alReal"] = Double(v.web.pageZoom)
        for _ in 0..<30 { _ = tecla("+", 24) }
        registro["maximo"] = Double(v.web.pageZoom)
        registro["acercarActivoEnMaximo"] = v.validateMenuItem(orden("Acercar"))
        for _ in 0..<2 { _ = tecla("-", 27) }
        registro["quedo"] = Double(v.web.pageZoom)
        imprimirYSalir()
    case "zoom-guardado":
        registro["cargo"] = await cargada("Inicio")
        registro["alAbrir"] = Double(v.web.pageZoom)
        imprimirYSalir()
    case "salir":
        // From a Hunter page the quit goes ahead once the page's waiting decisions are delivered (terminateLater).
        registro["cargo"] = await cargada("Inicio")
        registro["primera"] = v.applicationShouldTerminate(NSApp) != .terminateCancel
        registro["segunda"] = v.applicationShouldTerminate(NSApp) != .terminateCancel
        imprimirYSalir()
    case "salir-guardado":
        registro["cargo"] = await cargada("Inicio")
        registro["otraVez"] = v.applicationShouldTerminate(NSApp) != .terminateCancel
        imprimirYSalir()
    case "quit-no-answer", "quit-no-answer-signal":
        // A page whose hook never answers: Cmd+Q, or a stop signal, still ends the app, after the window's deadline.
        registro["cargo"] = await cargada("Inicio")
        // The page keeps the promise's resolver, as a pending fetch keeps its promise. When the promise it awaits is
        // garbage collected, WebKit ends callAsyncJavaScript at once ("Completion handler for function call is no longer
        // reachable"), so a promise nothing holds let the quit go on in under a second on the hosted runner.
        _ = await js("window.hunterBeforeQuit = () => new Promise(settle => { window.quitHeld = settle }); 1")
        printRecord()
        markQuit()
        if escenario == "quit-no-answer-signal" { kill(getpid(), SIGTERM) } else { _ = tecla("q", 12) }
        try? await Task.sleep(nanoseconds: 30_000_000_000)
        exit(9)  // the quit never ended the app
    case "salir-sin-servidor":
        // Nothing was started: there is no running Hunter to say it stays on.
        _ = await esperar(15) { !((registro["fallos"] as? [String]) ?? []).isEmpty }
        registro["sale"] = v.applicationShouldTerminate(NSApp) == .terminateNow
        imprimirYSalir()
    case "aviso":
        // The tap arrives while the first page is still loading: Decidir opens once it has.
        v.recibirAviso([Aviso.clave: "/decidir"])
        registro["cargo"] = await esperar { rutaActual() == "/decidir" }
        registro["ajeno"] = { v.recibirAviso(["ir": "/ajustes"]); return v.irAlCargar ?? "" }()
        registro["tabla"] = Aviso.destino("decidir") == "/decidir" && Aviso.destino("preparando") == "/?carril=panorama&etapa=1"
            && Aviso.destino("ajustes") == nil
        v.recibirAviso([Aviso.clave: "/?carril=panorama&etapa=1"])
        registro["preparando"] = await esperar { rutaActual() == "/" && (v.web.url?.query ?? "").contains("etapa=1") }
        imprimirYSalir()
    case "buscar":
        registro["cargo"] = await cargada("Inicio")
        var pedidos: [String] = []
        v.pedirBusqueda = { previa in pedidos.append(previa); return previa.isEmpty ? "interna" : nil }
        registro["buscar"] = pulsarOrden("Buscar…")
        registro["seleccion"] = await esperar { await js("window.getSelection().toString()") == "interna" } ? "interna" : await js("window.getSelection().toString()")
        _ = await js("window.getSelection().removeAllRanges()")
        registro["siguiente"] = pulsarOrden("Buscar siguiente")  // goes on with the last text, without asking again
        registro["otraSeleccion"] = await esperar { await js("window.getSelection().toString()") == "interna" }
        v.ultimaBusqueda = "zzz-no-existe"
        _ = pulsarOrden("Buscar siguiente")
        registro["sinResultado"] = await esperar { !((registro["avisos"] as? [String]) ?? []).isEmpty }
        registro["pedidos"] = pedidos
        imprimirYSalir()
    case "version":
        registro["cargo"] = await cargada("Inicio")
        _ = await esperar { v.itemDeVersion?.isEnabled == true }
        registro["enBarra"] = v.window.toolbar?.items.map { $0.itemIdentifier.rawValue } ?? []
        registro["quieto"] = leerControl()
        registro["menuActivo"] = v.validateMenuItem(orden("Buscar versión nueva…"))
        await fotoDeVentana("quieto")
        pulsarControl()
        registro["busquedasTrasClic"] = busquedas
        registro["buscando"] = leerControl()
        v.aviso!.encontro(ofertaEstable); v.aviso!.descarto()
        registro["oferta"] = leerControl()
        registro["guardada"] = v.ajustes.dictionary(forKey: AvisoDeVersion.clave) as? [String: String] ?? [:]
        await fotoDeVentana("oferta")
        pulsarControl()
        v.aviso!.encontro(ofertaDePrueba); v.aviso!.descarto()
        registro["ofertaPrueba"] = leerControl()
        await fotoDeVentana("oferta-prueba")
        pulsarControl()
        v.aviso!.fallo(); v.aviso!.terminoCiclo()
        registro["fallo"] = leerControl()
        await fotoDeVentana("fallo")
        pulsarControl()
        v.aviso!.encontro(ofertaDePrueba); v.aviso!.omitio(); v.aviso!.terminoCiclo()
        registro["trasOmitir"] = leerControl()
        registro["guardadaTrasOmitir"] = v.ajustes.dictionary(forKey: AvisoDeVersion.clave) != nil
        pulsarControl()
        v.aviso!.sinNovedad(); v.aviso!.terminoCiclo()
        registro["sinNovedad"] = leerControl()
        pulsarControl()
        v.aviso!.encontro(ofertaEstable); v.aviso!.extrajo(ofertaEstable); v.aviso!.descarto(); v.aviso!.terminoCiclo()
        registro["lista"] = leerControl()
        await fotoDeVentana("lista")
        pulsarControl()
        registro["listaTrasClic"] = leerControl()
        registro["busquedasAlFinal"] = busquedas
        v.mostrar(.abriendo)
        registro["menuEnEstado"] = v.validateMenuItem(orden("Buscar versión nueva…"))
        registro["controlEnEstado"] = leerControl()["activo"] as! Bool
        imprimirYSalir()
    case "version-entradas":
        // Every way to start a check ends in buscarActualizacion: the menu command, and the page's own button in Ajustes.
        registro["cargo"] = await cargada("Inicio")
        _ = await esperar { v.itemDeVersion?.isEnabled == true }
        v.aviso!.encontro(ofertaEstable); v.aviso!.descarto()
        registro["menu"] = pulsarOrden("Buscar versión nueva…")
        registro["busquedasTrasMenu"] = busquedas
        registro["trasMenu"] = leerControl()
        v.aviso!.terminoCiclo(); v.aviso!.encontro(ofertaEstable); v.aviso!.descarto()
        v.ir("/ajustes")
        registro["enAjustes"] = await cargada("Ajustes")
        _ = await js("document.querySelector('form[action=\"/ajustes/buscar-version\"] button').click()")
        registro["botonDeAjustes"] = await esperar { busquedas == 2 }
        registro["trasAjustes"] = leerControl()
        registro["alServidor"] = ((registro["externos"] as? [String]) ?? []).count
        imprimirYSalir()
    case "version-estrecha":
        registro["cargo"] = await cargada("Inicio")
        v.window.setContentSize(Ventana.minimo)
        v.aviso!.encontro(ofertaDePrueba); v.aviso!.descarto()
        _ = await esperar { v.itemDeVersion?.isEnabled == true }
        try? await Task.sleep(nanoseconds: 500_000_000)
        let b = v.botonDeVersion!
        registro["contenido"] = "\(Int(v.window.contentRect(forFrameRect: v.window.frame).width))"
        registro["enVentana"] = b.window != nil && !(b.superview?.isHidden ?? true)
        let r = b.convert(b.bounds, to: nil)
        registro["marco"] = "\(Int(r.minX))-\(Int(r.maxX))"
        registro["anchoVentana"] = Int(v.window.frame.width)
        registro["control"] = leerControl()
        await fotoDeVentana("estrecha")
        imprimirYSalir()
    case "version-recordada":
        registro["cargo"] = await cargada("Inicio")
        v.aviso!.encontro(ofertaDePrueba); v.aviso!.descarto()
        registro["estado"] = leerControl()
        imprimirYSalir()
    case "version-recordada-guardado", "version-anterior-guardado", "version-igual-guardado", "version-superada-guardado":
        // A new launch with the defaults of the earlier run: no check was asked, no network is involved.
        registro["cargo"] = await cargada("Inicio")
        _ = await esperar { v.itemDeVersion?.isEnabled == true }
        registro["estado"] = leerControl()
        registro["guardada"] = v.ajustes.dictionary(forKey: AvisoDeVersion.clave) != nil
        registro["busquedas"] = busquedas
        imprimirYSalir()
    case "version-canal":
        registro["cargo"] = await cargada("Inicio")
        canalDeLaPersona = "estable"
        v.aviso!.encontro(ofertaDePrueba); v.aviso!.descarto()
        _ = await esperar { v.itemDeVersion?.isEnabled == true }
        v.ir("/ajustes")  // the channel is the same as when the offer was found: it stays
        registro["enAjustes"] = await cargada("Ajustes")
        try? await Task.sleep(nanoseconds: 1_200_000_000)
        registro["igual"] = leerControl()["titulo"] as! String
        canalDeLaPersona = "prueba"
        v.ir("/segunda")
        _ = await cargada("Segunda")
        v.ir("/ajustes")
        _ = await cargada("Ajustes")
        registro["cambio"] = await esperar { v.aviso!.estado == .quieto }
        registro["trasCambio"] = leerControl()["titulo"] as! String
        registro["guardada"] = v.ajustes.dictionary(forKey: AvisoDeVersion.clave) != nil
        imprimirYSalir()
    case "deck-quit", "deck-close-quit", "deck-signal", "deck-update":
        // Against the real server: Por decidir, Postular then Descartar with the deck's own buttons, and a second
        // later, inside their 8 s wait, the way out the name says. The record is printed before it, since the app may
        // end at any point after; what reached the server, and when, is read on the server's side.
        registro["home"] = await esperar(30) { await js("location.pathname + ' ' + document.readyState") == "/ complete" }
        v.ir("/?carril=decidir")
        registro["deckLive"] = await esperar(30) {
            // "/" already deals the deck, so the lane's own address tells the new page from the one it replaces.
            await js("String(location.search === '?carril=decidir' && document.readyState === 'complete' && !!document.querySelector('#deck.live'))") == "true"
        }
        var chosen: [String] = []
        for act in ["aplicar", "descartar"] {
            chosen.append(await js("(document.querySelector('.deck-card:not([data-leaving]) .deck-title') || {}).textContent || ''"))
            _ = await js("document.querySelector('#deck [data-act=\(act)]').click()")
        }
        registro["chosen"] = chosen
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        if escenario == "deck-close-quit" {
            v.window.performClose(nil)  // only hides it: the page and its waiting decisions stay
            try? await Task.sleep(nanoseconds: 300_000_000)
            registro["visibleAfterClose"] = v.window.isVisible
        }
        registro["waiting"] = await js("document.querySelector('.deck-say').textContent")
        printRecord()
        markQuit()
        switch escenario {
        case "deck-signal":
            kill(getpid(), SIGTERM)  // a stop request from outside, as `kill` or a logout sends it
        case "deck-update":
            // What «Instalar y reiniciar» and a quit with an update waiting do before the app is replaced.
            v.apagarElServidor {
                FileHandle.standardOutput.write(Data("{\"ended\": \(Date().timeIntervalSince1970)}\n".utf8))
                exit(0)
            }
        default:
            // Cmd+Q through the real menu; a closed window is not shown again for it.
            _ = tecla("q", 12)
        }
        try? await Task.sleep(nanoseconds: 30_000_000_000)
        exit(9)  // the way out did not end the app
    case "portales-guardar", "portales-reemplaza", "portales-reemplaza-igual", "portales-niega":
        // Mis portales in Hunter's own window: the form hands the password to the window, which writes the Keychain item.
        // «reemplaza»: the list already holds another email of the host, so Touch ID comes first and the old item goes.
        // «niega»: the same, with Touch ID refused: nothing is read and nothing changes.
        let entorno = ProcessInfo.processInfo.environment
        Portales.seguridad = entorno["HUNTER_SEGURIDAD"]!
        Portales.desbloqueado = { true }
        registro["toques"] = 0
        Portales.autenticar = { _, fin in registro["toques"] = ((registro["toques"] as? Int) ?? 0) + 1; fin(escenario != "portales-niega") }
        _ = await esperar(20) { v.web?.url?.path == "/" && v.servidorDeFormularios != nil }
        registro["credencial"] = v.servidorDeFormularios != nil
        v.web.load(URLRequest(url: URL(string: "/prellenado", relativeTo: v.web.url)!.absoluteURL))
        _ = await esperar(15) { v.web.url?.path == "/prellenado" && !v.web.isLoading }
        registro["visible"] = await js("String(!document.querySelector('[data-portales]').hidden)")
        _ = await js("""
        (() => { const r = document.querySelector('[data-portales]');
          r.querySelector('[data-portal-host]').value = 'acme.wd1.myworkdayjobs.com';
          r.querySelector('[data-portal-cuenta]').value = '\(escenario == "portales-guardar" || escenario == "portales-reemplaza-igual" ? "ana@example.com" : "bob@example.com")';
          r.querySelector('[data-portal-clave]').value = 'Correct Horse "9" Battery!';
          r.querySelector('[data-portal-guardar]').click(); })()
        """)
        _ = await esperarEstadoDefinitivo()
        if escenario != "portales-niega" { _ = await esperar(20) { await js("document.querySelector('[data-portal-lista]').textContent").contains("acme.wd1.myworkdayjobs.com") } }
        registro["claveTrasGuardar"] = await js("document.querySelector('[data-portal-clave]').value")
        registro["estado"] = await js("document.querySelector('[data-portal-estado]').textContent")
        registro["lista"] = await js("document.querySelector('[data-portal-lista]').textContent")
        if escenario != "portales-guardar" { imprimirYSalir() }
        // Olvidar: the window deletes its Keychain item first, then tells the server.
        let antesDeOlvidar = await js("document.querySelector('[data-portal-estado]').textContent")
        _ = await js("document.querySelector('[data-portal-lista] button:nth-of-type(2)').click()")
        _ = await esperarEstadoDefinitivo(antes: antesDeOlvidar)
        _ = await esperar(20) { !(await js("document.querySelector('[data-portal-lista]').textContent")).contains("acme.wd1.myworkdayjobs.com") }
        registro["listaTrasOlvidar"] = await js("document.querySelector('[data-portal-lista]').textContent")
        imprimirYSalir()
    case "portales-olvida":
        // «Olvidar este portal» for a portal the list does not hold: every Keychain item of its host goes, by the host alone.
        let entorno = ProcessInfo.processInfo.environment
        Portales.seguridad = entorno["HUNTER_SEGURIDAD"]!
        Portales.desbloqueado = { true }
        _ = await esperar(20) { v.web?.url?.path == "/" && v.servidorDeFormularios != nil }
        registro["credencial"] = v.servidorDeFormularios != nil  // presence only, never its value
        v.web.load(URLRequest(url: URL(string: "/prellenado", relativeTo: v.web.url)!.absoluteURL))
        _ = await esperar(15) { v.web.url?.path == "/prellenado" && !v.web.isLoading }
        _ = await js("""
        (() => { const r = document.querySelector('[data-portales]');
          r.querySelector('[data-portal-host]').value = 'acme.wd1.myworkdayjobs.com';
          r.querySelector('[data-portal-olvidar]').click(); })()
        """)
        _ = await esperarEstadoDefinitivo()
        registro["estado"] = await js("document.querySelector('[data-portal-estado]').textContent")
        imprimirYSalir()
    case "formulario-llena", "formulario-sin-pase", "formulario-recarga", "formulario-mundos", "formulario-enlaces",
         "formulario-marcos", "formulario-tarde", "formulario-cierra", "formulario-cierra-con-texto", "formulario-dos-veces", "formulario-microfono",
         "formulario-cv", "formulario-cv-salir", "formulario-cv-ocupado", "formulario-cv-avanza", "formulario-adelanta", "formulario-adelanta-pagina",
         "envio-permiso", "envio-sin-permiso", "envio-reanuda", "envio-rechazo", "envio-manual",
         "entrar-guardada", "entrar-cancela", "entrar-crear", "entrar-otro-host", "entrar-revoca":
        // «Llenar en Hunter» against the real server: the fixture page stands in for the employer's address (loopback, http),
        // so the window's address rule lets loopback through and reports the employer address the server knows the role by.
        let entorno = ProcessInfo.processInfo.environment
        let base = URL(string: entorno["HUNTER_FORM_BASE"]!)!
        let pagina = entorno["HUNTER_FORM_PAGE"] ?? "greenhouse.html"
        let logica = URL(string: entorno["HUNTER_FORM_LOGICAL"]!)!
        let esEnvio = escenario.hasPrefix("envio-") || escenario.hasPrefix("entrar-")
        if escenario.hasPrefix("entrar-") {
            // Mis portales: a stand-in for /usr/bin/security (a folder of items), the person's Touch ID and their yes to a generated password.
            Portales.seguridad = entorno["HUNTER_SEGURIDAD"]!
            Portales.desbloqueado = { true }
            Portales.autenticar = { motivo, fin in
                anotar("touchId", motivo)
                // entrar-revoca: the person presses Olvidar (here, the server's own forget) while Touch ID is being answered.
                if escenario == "entrar-revoca", let servidor = v.servidorDeFormularios {
                    servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": logica.host ?? ""]) { _, _ in fin(true) }
                } else { fin(escenario != "entrar-cancela") }
            }
            Portales.confirmarCreacion = { host in anotar("ofrecio", host); return true }
        }
        let confirmationPath = logica.appendingPathComponent("confirmacion").path
        _ = await esperar(20) { v.web?.url?.path == "/" && v.servidorDeFormularios != nil }
        registro["credencial"] = v.servidorDeFormularios != nil
        v.almacenDeFormularios = .nonPersistent()
        v.colocarFormulario = { $0.setFrameOrigin(fueraDePantalla) }
        v.urlDelFormulario = { pedida in
            if escenario == "formulario-cv-avanza" { return URL(string: entorno["HUNTER_AVANZA_URL"]!)! }  // the Workday address this replica stands for
            if escenario == "formulario-adelanta" || escenario == "formulario-adelanta-pagina" { return pedida }  // the page Hunter's server chose (a Workday step or a single-page form), answered by the replica
            return base.appendingPathComponent(escenario == "formulario-enlaces" ? "enlaces.html" : pagina)
        }
        // The copies of the PDFs the window hands to a page go to the scenario's folder, never the person's temporary one.
        let temporal = carpeta.appendingPathComponent("temporal")
        try? FileManager.default.createDirectory(at: temporal, withIntermediateDirectories: true)
        // formulario-cv: what a Hunter that crashed left (its process is gone), what a running one keeps (this harness's own
        // parent, the test), and a folder that is no copy of Hunter's.
        let huerfana = temporal.appendingPathComponent("hunter-formulario-99999999-\(UUID().uuidString)")
        let viva = temporal.appendingPathComponent("hunter-formulario-\(getppid())-\(UUID().uuidString)")
        let ajena = temporal.appendingPathComponent("hunter-formulario-de-otra-app")
        if escenario == "formulario-cv" {
            for c in [huerfana, viva, ajena] { try? FileManager.default.createDirectory(at: c.appendingPathComponent("x"), withIntermediateDirectories: true) }
        }
        v.configurarFormulario = { f in
            f.temporal = temporal
            // formulario-cv-avanza: the window believes it is on a Workday tenant's address; a replica page answers it (no network, no account).
            // The replica is required: without it nothing is loaded at all, so the tenant's real address is never contacted.
            if escenario == "formulario-cv-avanza" || escenario == "formulario-adelanta" || escenario == "formulario-adelanta-pagina" {
                let html = (entorno["HUNTER_AVANZA_HTML"].flatMap { try? String(contentsOfFile: $0, encoding: .utf8) })
                registro["replica"] = html != nil
                f.cargar = { web, url in if let html { web.loadSimulatedRequest(URLRequest(url: url), responseHTML: html) } }
            }
            f.elegirArchivos = { _ in anotar("pidioArchivo", "formulario"); return nil }
            if escenario.hasPrefix("formulario-cv") {
                espia = EspiaDelPanel(f)
                f.web.uiDelegate = espia
                f.window.appearance = NSAppearance(named: .aqua)  // the same light field on every Mac, whatever its own setting
            }
            // The sending scenarios reach loopback only: the page's form posts to a receiver of the test, never to a real site.
            f.permitir = { $0.host == "127.0.0.1" || (!esEnvio && DestinoFormulario.permite($0)) }
            // The person's answer to «¿Llenar tus datos en …?», and every host it was asked about.
            f.confirmarSitio = { sitio, _ in
                registro["preguntoPor"] = (registro["preguntoPor"] as? [String] ?? []) + [sitio]
                return entorno["HUNTER_FORM_CONFIRM"] != "no"
            }
            let incrustada = entorno["HUNTER_FORM_EMBEDDED"].flatMap { URL(string: $0) }
            f.direccionAlServidor = { u in
                guard u.host == "127.0.0.1" else { return u }
                if u.path.hasSuffix(pagina) { return logica }
                // The receiver's answer to a send stands for the employer's own confirmation page.
                if esEnvio && u.path == confirmationPath { return logica.appendingPathComponent("confirmation") }
                // formulario-marcos: the page frames a third party's widget and the role's own known-system form.
                if u.path.hasSuffix("/widget.html") { return URL(string: "https://widget.fictional.example/chat")! }
                if u.path.hasSuffix("/greenhouse.html"), let i = incrustada { return i }
                return u
            }
        }
        // formulario-adelanta-pagina starts from Preparando's own page (HUNTER_FORM_GRANT_PATH), with the role already queued on the server:
        // the page's script must ask the window for it, as the person's «Abrir y llenar» leaves it.
        registro["desdeLaPagina"] = escenario == "formulario-adelanta-pagina" && entorno["HUNTER_FORM_GRANT_PATH"] != nil
        if let path = entorno["HUNTER_FORM_GRANT_PATH"] {
            v.web.load(URLRequest(url: URL(string: path, relativeTo: v.web.url)!.absoluteURL))
        } else if escenario == "formulario-adelanta" {
            v.adelantar()  // what the walk's page asks after «Adelantar»: the server names the role
        } else {
            v.abrirFormulario(clave: entorno["HUNTER_FORM_KEY"]!)
        }
        let abierta = await esperar(15) { v.formularios.last != nil }
        registro["abierta"] = abierta
        guard abierta, let f = v.formularios.last else { imprimirYSalir() }
        _ = await esperar(15) { !f.web.isLoading && f.web.url != nil }
        registro["titulo"] = f.window.title
        func panel() async -> Bool { await jsF("!!document.getElementById('mi-busqueda-panel')") == "1" }
        func mirar(_ clave: String) async {
            registro[clave] = [await jsF(valoresDelFormulario), await jsF("[window.submitted, window.clicked, JSON.stringify(window.clickLog), window.uploads.length].join('|')")]
            registro[clave + "Panel"] = await panel()
        }
        switch escenario {
        case "formulario-llena", "formulario-recarga", "formulario-mundos":
            registro["lleno"] = await esperar(15) { await panel() }
            await mirar("alCargar")
            if escenario == "formulario-recarga" {
                let antes = f.carga
                f.web.reload()
                _ = await esperar(10) { f.carga != antes }
                _ = await esperar(15) { !f.web.isLoading }
                try? await Task.sleep(nanoseconds: 2_500_000_000)  // time enough for a bridge that were going to ask again
                registro["cargaNueva"] = f.carga != antes
                await mirar("trasRecargar")
            }
            if escenario == "formulario-mundos" {
                let pagina = "[typeof webkit, typeof (window.webkit && webkit.messageHandlers && webkit.messageHandlers.hunter), typeof MiBusquedaForm, typeof HunterPuente, typeof HunterAvanzar].join('|')"
                registro["mundoDeLaPagina"] = await jsF(pagina)
                registro["mundoPropio"] = await jsF("[typeof MiBusquedaForm, typeof HunterPuente, typeof HunterAvanzar, typeof webkit.messageHandlers.hunter].join('|')", mundo: VentanaFormulario.mundo)
                registro["intentoDeLaPagina"] = await jsF("(() => { try { webkit.messageHandlers.hunter.postMessage({type: 'fill', fields: []}); return 'enviado'; } catch (e) { return 'sin-puente'; } })()")
                registro["avisoDeLaPagina"] = await jsF("typeof window.webkit")
            }
        case "envio-manual":
            let ready = await esperar(15) {
                await jsF("MiBusquedaForm.inspect().state === 'ready'", mundo: VentanaFormulario.mundo) == "1"
            }
            guard ready else { registro["error"] = "Form not ready"; imprimirYSalir() }
            // The site renames a question after the fill: the measure that reaches Hunter must say it is incomplete.
            if entorno["HUNTER_FORM_RENAME"] == "1" { _ = await jsF("document.querySelector('input[name=first_name]').name = 'nombre'") }
            let center = await jsF("(() => {const r = document.querySelector('[type=submit]').getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2].join(',')})()")
            let xy = center.split(separator: ",").compactMap { Double($0) }
            guard xy.count == 2 else { registro["error"] = "Submit not found"; imprimirYSalir() }
            // An AppKit click delivered only to this offscreen WebKit view is trusted; a page-world click is not.
            let point = f.web.convert(NSPoint(x: xy[0], y: f.web.isFlipped ? xy[1] : f.web.bounds.height - xy[1]), to: nil)
            for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
                let event = NSEvent.mouseEvent(with: type, location: point, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                               windowNumber: f.window.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
                if type == .leftMouseDown { f.web.mouseDown(with: event) } else { f.web.mouseUp(with: event) }
            }
            func readPanel(_ stage: String, _ words: String) async {
                _ = await esperar(10, cada: 300_000_000) {
                    guard let pdf = try? await f.web.pdf(), let text = PDFDocument(data: pdf)?.string else { return false }
                    let shown = text.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                    registro[stage] = shown
                    return shown.contains(words)
                }
            }
            await readPanel("afterClick", "Resultado desconocido")
            registro["manualSubmit"] = await jsF("sessionStorage.observed")
            v.abrirFormulario(clave: f.clave)
            await readPanel("afterResume", "Ya pulsaste Enviar")
            let before = f.carga
            f.web.reload()
            registro["newLoad"] = await esperar { f.carga != before && !f.web.isLoading }
            await readPanel("afterReload", "Ya pulsaste Enviar")
        case "envio-permiso", "envio-sin-permiso", "envio-reanuda", "envio-rechazo":
            // Whether Hunter presses the one final button is decided by the server from the person's permit: with a live
            // one the bridge asks, the press script comes back and runs here; with none the server stays silent. The page
            // counts its submits and every click that reaches it; its form posts to the test's loopback receiver, which counts
            // what arrives. The employer fixture keeps its click counters across navigation in session storage.
            let senal = entorno["HUNTER_FORM_SENAL"].map { URL(fileURLWithPath: $0, isDirectory: true) }
            func llegoAlReceptor() async -> Bool { f.web.url?.path == confirmationPath }
            registro["lleno"] = await esperar(15) { await panel() }
            if escenario == "envio-reanuda" {
                // The window is open without a permit. The test's side gives the real permit once the window has been quiet
                // for a while (it counts what the bridge asked meanwhile); the person's next press of «Llenar en Hunter»
                // brings this window forward, and that alone makes the bridge ask again.
                try? Data().write(to: senal!.appendingPathComponent("lleno"))
                registro["permisoDado"] = await esperar(40) { FileManager.default.fileExists(atPath: senal!.appendingPathComponent("permiso").path) }
                v.abrirFormulario(clave: entorno["HUNTER_FORM_KEY"]!)
            }
            if escenario == "envio-permiso" || escenario == "envio-reanuda" {
                registro["presiono"] = await esperar(40) { await llegoAlReceptor() }
                try? await Task.sleep(nanoseconds: 6_000_000_000)  // time enough for a second press and for the outcome report
                func estado() async -> [String] { [f.web.url?.path ?? "", await jsF("document.body.innerText.includes('Thank you for applying')")] }
                registro["trasEnviar"] = await estado()
                // Reload and Back on the page the send answered with must not send the application again, and the answer stays.
                let antes = f.carga
                f.web.reload()
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                registro["trasRecargar"] = await estado()
                registro["cargaIgual"] = f.carga == antes
                f.web.load(URLRequest(url: base.appendingPathComponent("bien.html")))
                _ = await esperar(10) { f.web.url?.path == "/bien.html" && !f.web.isLoading }
                registro["observed"] = await jsF("sessionStorage.observed")
                f.web.goBack()
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                registro["trasVolver"] = await estado()
                f.web.goForward()
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                registro["trasAdelante"] = await estado()
            } else {
                try? await Task.sleep(nanoseconds: 8_000_000_000)  // time enough for a bridge that were going to ask and press
                await mirar("alFinal")
                // Read what WebKit draws, including the closed shadow panel, not the bridge's last message.
                if let data = try? await f.web.pdf(), let text = PDFDocument(data: data)?.string {
                    registro["panelTexto"] = text.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                }
            }
            registro["envioNativo"] = await jsF("typeof HunterEnviar", mundo: VentanaFormulario.mundo)
            registro["envioEnLaPagina"] = await jsF("typeof HunterEnviar")
        case "entrar-guardada", "entrar-cancela", "entrar-crear", "entrar-otro-host", "entrar-revoca":
            // The page is a loopback fixture mapped onto the address the test gives; the sign-in script runs in the window's own world.
            // The press is awaited where it shows (the page counts it); the script then ends at once, because the fixture hides its
            // form, and the outcome report follows. The scenarios that press nothing get a fixed time to (wrongly) do it.
            // The create-account page offers a password once the person has typed their email.
            if escenario == "entrar-crear" {
                _ = await jsF("(() => { const e = document.getElementById('email'); e.value = 'ana@example.com'; e.dispatchEvent(new Event('change', { bubbles: true })); return 1; })()")
            }
            if escenario == "entrar-guardada" { _ = await esperar(40) { await jsF("window.pressed") == "1" } }
            try? await Task.sleep(nanoseconds: escenario == "entrar-guardada" ? 3_000_000_000 : 6_000_000_000)
            registro["enviado"] = await jsF("JSON.stringify(window.seen || [])")
            registro["campos"] = await jsF(valoresDelFormulario)
            registro["contadores"] = await jsF("[window.pressed, window.created].join('|')")
            registro["claveEnLaPagina"] = await jsF("typeof HunterEntrar")
            registro["claveEnSuMundo"] = await jsF("typeof HunterEntrar", mundo: VentanaFormulario.mundoEntrar)
            registro["claveEnElMundoDelLlenado"] = await jsF("typeof HunterEntrar", mundo: VentanaFormulario.mundo)
            registro["primeraEscritura"] = await jsF("String(window.firstTyped || '')")
            if escenario == "entrar-revoca" {
                // The portal goes on to another page: the line about the withdrawn password shows there, and nothing is clicked.
                f.web.load(URLRequest(url: base.appendingPathComponent("siguiente.html")))
                // The other document of the same fictitious portal: its own marker and its own counter, then the notice it shows.
                let llego = await esperar(20) {
                    guard f.web.url?.path == "/siguiente.html", !f.web.isLoading else { return false }
                    return await jsF("window.marker") == "siguiente"
                }
                registro["segundoDocumento"] = llego ? "siguiente" : ""
                func textoVisible() async -> String {
                    guard let datos = try? await f.web.pdf(), let texto = PDFDocument(data: datos)?.string else { return "" }
                    return texto.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                }
                _ = await esperar(40) { await textoVisible().contains("dejó de estar vigente") }
                registro["avisoSiguiente"] = await textoVisible()
                registro["clicsSiguiente"] = await jsF("String(window.pressed)")
            }
        case "formulario-dos-veces":
            registro["lleno"] = await esperar(15) { await panel() }
            registro["flechasAlAbrir"] = [f.botonAtras?.isEnabled ?? true, f.botonAdelante?.isEnabled ?? true]
            f.window.orderOut(nil)
            v.abrirFormulario(clave: entorno["HUNTER_FORM_KEY"]!)  // the second press, window hidden
            v.abrirFormulario(clave: entorno["HUNTER_FORM_KEY"]!)  // and a third
            try? await Task.sleep(nanoseconds: 4_000_000_000)  // time enough for a second window to open and fill
            registro["ventanasTrasPulsar"] = v.formularios.count
            registro["alFrente"] = f.window.isVisible
            registro["mismaVentana"] = v.formularios.first === f
        case "formulario-sin-pase":
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            await mirar("alCargar")
        case "formulario-marcos":
            registro["lleno"] = await esperar(15) { await panel() }
            // The page frames the widget at two seconds and the form at four: wait for the framed form's panel, then give the widget time to (wrongly) get its own.
            _ = await esperar(60) { await jsF("[...document.querySelectorAll('iframe')].some(f => { const d = f.contentDocument; return !!d && !!d.getElementById('mi-busqueda-panel'); })") == "1" }
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            registro["marcos"] = await jsF("document.querySelectorAll('iframe').length")
        case "formulario-microfono":
            registro["lleno"] = await esperar(15) { await panel() }
            // The page asks for the microphone itself. This binary has no microphone usage text, so WebKit would deny the
            // request by itself: only Hunter's own message proves the page script rejected it before any system prompt.
            _ = await jsF("(window.micro = 'esperando', navigator.mediaDevices.getUserMedia({audio: true}).then(() => { window.micro = 'concedido' }, e => { window.micro = e.name + ': ' + e.message }), 1)")
            _ = await esperar(15) { await jsF("window.micro") != "esperando" }
            registro["microfono"] = await jsF("window.micro")
            registro["delegado"] = f.responds(to: #selector(WKUIDelegate.webView(_:requestMediaCapturePermissionFor:initiatedByFrame:type:decisionHandler:)))
        case "formulario-cv", "formulario-cv-salir":
            registro["lleno"] = await esperar(15) { await panel() }
            await mirar("alCargar")
            registro["textoDelCampo"] = await textoDelCampo(f, "resume")
            registro["subidas"] = await jsF("JSON.stringify(window.uploads)")
            let raiz = f.carpetaDeCopias
            registro["copias"] = copiasEn(raiz)
            registro["otrasCarpetas"] = [huerfana, viva, ajena].map { FileManager.default.fileExists(atPath: $0.path) }
            if escenario == "formulario-cv-salir" {
                v.applicationWillTerminate(Notification(name: NSApplication.willTerminateNotification))
            } else {
                f.window.close()
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
            registro["copiasDespues"] = copiasEn(raiz)
            registro["carpetaDespues"] = raiz.map { FileManager.default.fileExists(atPath: $0.path) } ?? true
        case "formulario-cv-avanza":
            // The replica of a Workday application: CV, a menu, two steps, Review. What it proves is in the record: the file the page
            // received, the clicks that reached it, how far it got and what was sent. The abstention cases change the page or the person.
            let caso = entorno["HUNTER_AVANZA_CASO"] ?? "dos-avances"
            func estado() async -> String {
                await jsF("JSON.stringify({paso: window.paso, tecla: window.tecla || null, orden: window.orden || null, tiempos: window.tiempos || null, clicks: window.clickLog, enviado: window.submitted, subidas: window.uploads, primero: document.getElementById('first').value, genero: document.getElementById('gender').textContent})")
            }
            if caso == "toca" {
                // The step appears now and the person's trusted key follows at once, before the window's deferred fill has asked for anything.
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                // The window's own world records each fill request with the time it was made and whether it carries the step's First Name, so the
                // order key → request is observed, not inferred from two intervals.
                _ = await jsF("""
                    globalThis.peticiones = []; const nativo = webkit.messageHandlers.hunter; const enviar = nativo.postMessage.bind(nativo);
                    nativo.postMessage = (m) => { if (m && m.type === 'fill') peticiones.push({t: performance.now(), primero: (m.fields || []).some((c) => /first name/i.test(c.label || ''))}); return enviar(m); };
                    """, mundo: VentanaFormulario.mundo)
                _ = await jsF("window.mostrarPaso1()")
                let tecla = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                                             windowNumber: f.window.windowNumber, context: nil, characters: "a", charactersIgnoringModifiers: "a", isARepeat: false, keyCode: 0)!
                f.web.keyDown(with: tecla)
            }
            registro["lleno"] = await esperar(20) { await panel() }
            if caso == "dos-avances" {
                registro["llegoARevision"] = await esperar(45, cada: 500_000_000) { await jsF("window.paso") == "3" }
                try? await Task.sleep(nanoseconds: 2_000_000_000)  // time enough for a press that should not come
                registro["enRevision"] = await estado()
                _ = await jsF("window.volverAEditar()")
                registro["linkedinAntes"] = await jsF("document.getElementById('linkedin').value")
                _ = await jsF("document.getElementById('linkedin').value = ''")  // a field the journey filled, emptied by the person
                try? await Task.sleep(nanoseconds: 4_000_000_000)  // the window's follow-up of a changed page, if it were going to write
                registro["linkedinTrasEditar"] = await jsF("document.getElementById('linkedin').value")
                registro["trasEditar"] = await estado()
                registro["apodoTrasEditar"] = await jsF("document.getElementById('nick').value")
            } else {
                if caso == "sin-cambio" {
                    // The stop line comes after the press and the window's wait to see the page leave (about 8 s on a fast machine): wait for the line itself, not a fixed time.
                    _ = await esperar(40, cada: 500_000_000) {
                        guard let pdf = try? await f.web.pdf(), let texto = PDFDocument(data: pdf)?.string else { return false }
                        return texto.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ").contains("la página no cambió")
                    }
                }
                try? await Task.sleep(nanoseconds: 10_000_000_000)
                registro["final"] = await estado()
                if caso == "toca" { registro["peticiones"] = await jsF("JSON.stringify(globalThis.peticiones || null)", mundo: VentanaFormulario.mundo) }
                if caso == "sin-cambio" {
                    // The picture of the notice beside «Comprobar ahora», kept in the scenario's folder for the visual check after the code review.
                    let ajuste = WKSnapshotConfiguration()
                    ajuste.snapshotWidth = NSNumber(value: Double(f.web.bounds.width) * 2)
                    let destino = carpeta.appendingPathComponent("aviso-sin-cambio.png")
                    if let foto: NSImage = await withCheckedContinuation({ c in f.web.takeSnapshot(with: ajuste) { i, _ in c.resume(returning: i) } }),
                       let cg = foto.cgImage(forProposedRect: nil, context: nil, hints: nil),
                       let datos = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) {
                        do { try datos.write(to: destino) } catch { registro["avisoError"] = "\(error)" }
                    }
                    registro["avisoImagen"] = ((try? FileManager.default.attributesOfItem(atPath: destino.path)[.size] as? Int) ?? 0) > 1000
                }
                if let pdf = try? await f.web.pdf(), let texto = PDFDocument(data: pdf)?.string {
                    registro["panelFinal"] = texto.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                }
            }
        case "formulario-adelanta":
            // «Adelantar sin ti hasta Revisión» on the replica: the window opens behind the main one without taking the keyboard, goes
            // through both steps to Review, tells Hunter's server so and asks for the next role (there is none).
            registro["direccion"] = f.web.url?.absoluteString ?? ""
            registro["adelantada"] = f.adelantada
            registro["llegoARevision"] = await esperar(45, cada: 500_000_000) { await jsF("window.paso") == "3" }
            registro["informo"] = await esperar(15, cada: 250_000_000) { v.adelantando == nil }
            try? await Task.sleep(nanoseconds: 2_000_000_000)  // time enough for a press that should not come
            registro["enRevision"] = await jsF("JSON.stringify({paso: window.paso, clicks: window.clickLog, enviado: window.submitted})")
            let orden = NSApp.orderedWindows
            registro["detras"] = (orden.firstIndex(of: f.window) ?? -1) > (orden.firstIndex(of: v.window) ?? Int.max)
            registro["teclado"] = f.window.isKeyWindow
            registro["mostrada"] = f.mostrada
            f.window.close()
            try? await Task.sleep(nanoseconds: 500_000_000)
            registro["paginaPrincipal"] = v.web?.url?.path ?? ""  // closing a window the person never had in front asks nothing
        case "formulario-adelanta-pagina":
            // The same run over a single-page form (a replica of its invented page, no network): the window opens behind, fills the whole
            // form, tells Hunter's server «lista» and asks for the next role (there is none). It presses nothing.
            registro["direccion"] = f.web.url?.absoluteString ?? ""
            registro["adelantada"] = f.adelantada
            registro["informo"] = await esperar(45, cada: 500_000_000) { v.adelantando == nil }
            try? await Task.sleep(nanoseconds: 2_000_000_000)  // time enough for a press that should not come
            registro["alFinal"] = [await jsF(valoresDelFormulario), await jsF("[window.submitted, window.clicked, JSON.stringify(window.clickLog), window.uploads.length].join('|')")]
            let orden = NSApp.orderedWindows
            registro["detras"] = (orden.firstIndex(of: f.window) ?? -1) > (orden.firstIndex(of: v.window) ?? Int.max)
            registro["teclado"] = f.window.isKeyWindow
            registro["mostrada"] = f.mostrada
            f.window.close()
            try? await Task.sleep(nanoseconds: 500_000_000)
            registro["paginaPrincipal"] = v.web?.url?.path ?? ""
        case "formulario-cv-ocupado":
            // The panel is drawn once the CV field's hand-off has ended, so the folder of copies is read after it.
            registro["lleno"] = await esperar(15) { await panel() }
            registro["subidas"] = await jsF("JSON.stringify(window.uploads)")
            registro["enElCampo"] = await jsF("(f => f.length + '|' + (f[0] ? f[0].name + '|' + f[0].size : ''))(document.getElementById('resume').files)")
            registro["carpeta"] = f.carpetaDeCopias != nil
            registro["copias"] = copiasEn(f.carpetaDeCopias)
        case "formulario-tarde":
            registro["lleno"] = await esperar(20) { await panel() }
            await mirar("alCargar")
        case "formulario-cierra", "formulario-cierra-con-texto":
            if escenario == "formulario-cierra-con-texto" {
                _ = await js("(() => { const t = document.createElement('textarea'); document.body.append(t); t.value = 'algo que aún no guardé'; })()")
            }
            registro["antes"] = v.web.url?.path ?? ""
            f.window.close()
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            registro["despues"] = [v.web.url?.path ?? "", v.web.url?.query ?? ""]
            registro["ventanas"] = v.formularios.count
        default:  // formulario-enlaces
            func ir(_ id: String) async -> [String] {
                let antes = f.web.url?.absoluteString ?? ""
                _ = await jsF("document.getElementById('\(id)').click()")
                try? await Task.sleep(nanoseconds: 1_200_000_000)
                let ahora = f.web.url?.absoluteString ?? ""
                return [id, ahora == antes ? "igual" : ahora, await jsF("document.title")]
            }
            var vistos: [[String]] = []
            for id in ["linkedin", "http", "mailto", "archivo", "descarga", "salto", "otraVentana"] { vistos.append(await ir(id)) }
            registro["tras"] = vistos
            registro["ventanas"] = v.formularios.count
            registro["controlPositivo"] = await ir("bien")
            f.abrirEnChrome()  // the page the window shows now, handed to the default browser
        }
        imprimirYSalir()
    default:
        imprimirYSalir(2)
    }
}
// A scenario starts only once Ventana has finished launching. AppKit delivers didFinishLaunching from the run loop when
// the launch event arrives, so a task started before app.run() sometimes ran first on a slow Mac, while the window, its
// web view and the menu were still nil: an implicitly unwrapped one trapped, and the harness died with SIGTRAP, printing
// nothing. A task made here runs after every observer of the notification, Ventana's own included.
NotificationCenter.default.addObserver(forName: NSApplication.didFinishLaunchingNotification, object: nil, queue: nil) { _ in
    Task { @MainActor in await correrEscenario() }
}
app.run()
