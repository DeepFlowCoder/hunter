// busqueda                         the app (what a double click on Hunter.app runs)
// busqueda --pdf in.html out.pdf   print one file, no window (tooling/documents.py)
// busqueda --texto in.pdf out.txt  read a PDF's text, no window (tooling/bank.py)
// busqueda --aviso "texto"         post the daily notice as Hunter and exit (tooling/daily_notice.py)
import AppKit

let args = CommandLine.arguments
if args.count == 4 && args[1] == "--texto" {
    exit(extraerTexto(entrada: URL(fileURLWithPath: args[2]), salida: URL(fileURLWithPath: args[3])))
} else if args.count == 4 && args[1] == "--pdf" {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let impresora = Impresora(entrada: URL(fileURLWithPath: args[2]), salida: URL(fileURLWithPath: args[3]))
    DispatchQueue.main.async { impresora.empezar() }
    app.run()
} else if args.count == 3 && args[1] == "--aviso" {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    DispatchQueue.main.async { Aviso.enviar(args[2]) }
    app.run()
} else {
    let aqui = URL(fileURLWithPath: args[0]).resolvingSymlinksInPath().deletingLastPathComponent()
    let app = NSApplication.shared
    let ventana = Ventana(servidor: aqui.appendingPathComponent("servidor"))
    app.delegate = ventana
    app.setActivationPolicy(.regular)
    app.run()
}
