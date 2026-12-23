// busqueda                         the app (what a double click on Hunter.app runs)
// busqueda --pdf in.html out.pdf [margin-v-mm margin-h-mm [height-mm]]
//                                  print one file, no window (tooling/documents.py)
// busqueda --texto in.pdf out.txt  read a PDF's text, no window (tooling/bank.py)
// busqueda --cifrar | --descifrar  AES-GCM over stdin, no window (tooling/ofertas.py)
// busqueda --apns                 send the daily push to paired iPhones through APNs, no window (tooling/apns.py)
// busqueda --aviso "texto"         post the daily notice as Hunter and exit (tooling/daily_notice.py)
import AppKit

let args = CommandLine.arguments
if args.count == 2 && (args[1] == "--cifrar" || args[1] == "--descifrar") {
    exit(Cifrado.ejecutar(descifrando: args[1] == "--descifrar"))
} else if args.count == 2 && args[1] == "--apns" {
    exit(Apns.ejecutar())
} else if args.count == 4 && args[1] == "--texto" {
    exit(extraerTexto(entrada: URL(fileURLWithPath: args[2]), salida: URL(fileURLWithPath: args[3])))
} else if [4, 6, 7].contains(args.count) && args[1] == "--pdf" {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let medidas = args.dropFirst(4).compactMap { Double($0) }
    let impresora = Impresora(entrada: URL(fileURLWithPath: args[2]), salida: URL(fileURLWithPath: args[3]),
                              medidas: medidas.count == args.count - 4 ? medidas : [])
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
