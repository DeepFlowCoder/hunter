// Test harness for tooling/ventana: runs the real Ventana class (real WKWebView, menu, window)
// with the parts that touch the person's Mac replaced by recorders, and drives it from inside
// the process, so no Accessibility or Screen Recording permission and no human click is needed.
//
//   harness <escenario> <servidor> <carpeta> [plazo]
//
// Prints one JSON object on stdout when the scenario ends (or the app quits itself).
import AppKit
import WebKit

let args = CommandLine.arguments
let escenario = args[1]
let carpeta = URL(fileURLWithPath: args[3])
var registro: [String: Any] = ["externos": [String](), "fallos": [String](), "avisos": [String]()]

func imprimirYSalir(_ code: Int32 = 0) -> Never {
    registro["escenario"] = escenario
    let d = try! JSONSerialization.data(withJSONObject: registro, options: [.sortedKeys])
    FileHandle.standardOutput.write(d + Data("\n".utf8))
    exit(code)
}
func anotar(_ k: String, _ v: String) { registro[k, default: [String]()] = ((registro[k] as? [String]) ?? []) + [v] }

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let v = Ventana(servidor: URL(fileURLWithPath: args[2]), plazoEntrada: args.count > 4 ? Double(args[4])! : 20)
v.abrirExterno = { anotar("externos", $0.absoluteString) }
v.elegirDestino = { nombre in anotar("pidioGuardar", nombre); let u = carpeta.appendingPathComponent("guardado.pdf"); return (u, Ventana.identidad(u)) }
v.elegirArchivos = { _ in anotar("pidioArchivo", "si"); return [carpeta.appendingPathComponent("importar.csv")] }
v.mostrarFallo = { anotar("fallos", $0) }
v.avisar = { anotar("avisos", $0) }
app.delegate = v

@MainActor func js(_ s: String) async -> String {
    await withCheckedContinuation { c in
        v.web.evaluateJavaScript(s) { r, _ in c.resume(returning: "\(r ?? "")") }
    }
}
@MainActor func esperar(_ segundos: Double = 10, _ cond: () async -> Bool) async -> Bool {
    let fin = Date().addingTimeInterval(segundos)
    while Date() < fin { if await cond() { return true }; try? await Task.sleep(nanoseconds: 100_000_000) }
    return false
}
@MainActor func tecla(_ c: String, _ code: UInt16) -> Bool {
    let e = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: .command, timestamp: 0,
                             windowNumber: v.window?.windowNumber ?? 0, context: nil, characters: c,
                             charactersIgnoringModifiers: c, isARepeat: false, keyCode: code)!
    if v.window?.isKeyWindow == false, c == "w" {
        // No user has activated this app, so a menu command finds no key window to act on:
        // send the menu item's own action to the window instead of dropping it.
        let item = NSApp.mainMenu!.items.flatMap { $0.submenu?.items ?? [] }.first { $0.keyEquivalent == c }!
        return NSApp.sendAction(item.action!, to: v.window, from: item)
    }
    return NSApp.mainMenu!.performKeyEquivalent(with: e)
}
@MainActor func cargada(_ titulo: String) async -> Bool { await esperar { await js("document.title") == titulo } }

Task { @MainActor in
    // Test windows stay nearly invisible so a run never puts a blank window on the screen of whoever is working;
    // fully transparent ones are not rendered, and the pages would never load.
    v.window.alphaValue = 0.01
    v.window.ignoresMouseEvents = true
    switch escenario {
    case "enlaces":
        registro["cargo"] = await cargada("Inicio")
        for id in ["ext", "ext2", "nav", "mail", "script", "interno"] {
            _ = await js("document.getElementById('\(id)').click()")
            try? await Task.sleep(nanoseconds: 700_000_000)
        }
        registro["urlTrasInterno"] = v.web.url?.path ?? ""
        registro["tituloTrasInterno"] = await js("document.title")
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
    default:
        imprimirYSalir(2)
    }
}
app.run()
