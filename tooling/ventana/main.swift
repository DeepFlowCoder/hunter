// busqueda                         the app (what a double click on Hunter.app runs)
// busqueda --pdf in.html out.pdf [margin-v-mm margin-h-mm [height-mm]]
//                                  print one file, no window (tooling/documents.py)
// busqueda --texto in.pdf out.txt  read a PDF's text, no window (tooling/bank.py)
// busqueda --cifrar | --descifrar  AES-GCM over stdin, no window (tooling/ofertas.py)
// busqueda --apns                 send the daily push to paired iPhones through APNs, no window (tooling/apns.py)
// busqueda --aviso "texto" [--ir decidir|preparando]
//                                  post a notice as Hunter and exit; a tap opens that table's page (tooling/daily_notice.py,
//                                  tooling/aviso_fila.py)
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
} else if (args.count == 3 || (args.count == 5 && args[3] == "--ir")) && args[1] == "--aviso" {
    // The destination comes from Aviso.destinos by name; any other name exits 1 before anything is posted.
    guard let destino = Aviso.destino(args.count == 5 ? args[4] : "decidir") else { exit(1) }
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    DispatchQueue.main.async { Aviso.enviar(args[2], destino: destino) }
    app.run()
} else {
    let aqui = URL(fileURLWithPath: args[0]).resolvingSymlinksInPath().deletingLastPathComponent()
    let app = NSApplication.shared
    let ventana = Ventana(servidor: aqui.appendingPathComponent("servidor"))
    app.delegate = ventana
    app.setActivationPolicy(.regular)
    app.run()
}
