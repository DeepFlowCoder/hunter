// busqueda                         the app (what a double click on Hunter.app runs)
// busqueda --pdf in.html out.pdf   print one file, no window (tooling/documents.py)
import AppKit

let args = CommandLine.arguments
if args.count == 4 && args[1] == "--pdf" {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let impresora = Impresora(entrada: URL(fileURLWithPath: args[2]), salida: URL(fileURLWithPath: args[3]))
    DispatchQueue.main.async { impresora.empezar() }
    app.run()
} else {
    let aqui = URL(fileURLWithPath: args[0]).resolvingSymlinksInPath().deletingLastPathComponent()
    let app = NSApplication.shared
    let ventana = Ventana(servidor: aqui.appendingPathComponent("servidor"))
    app.delegate = ventana
    app.setActivationPolicy(.regular)
    app.run()
}
