// Asks Sparkle, through Hunter's own Actualizador, what a list offers on the person's channel, and prints one line:
// «OFRECE:<versión>» or «OFRECE:nada». Runs inside a throwaway app bundle (tests/test_canal_sparkle.py) that has
// the test key and the version the case needs; HUNTER_LISTA_URL says where the list is and SONDA_SERVIDOR is a
// `servidor` stand-in that answers `--canal` from the test's own data folder.
import AppKit

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let servidor = URL(fileURLWithPath: ProcessInfo.processInfo.environment["SONDA_SERVIDOR"] ?? "/nonexistent")

func canal() -> String {
    let p = Process()
    p.executableURL = servidor
    p.arguments = ["--canal"]
    let tubo = Pipe()
    p.standardOutput = tubo
    guard (try? p.run()) != nil else { return "" }
    let salida = String(decoding: tubo.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
    p.waitUntilExit()
    return salida
}

let actualizador = Actualizador(canalElegido: canal, apagarServidor: { $0() }, antesDeReiniciar: {})
actualizador.alSondear = { version in
    print("OFRECE:\(version ?? "nada")")
    exit(0)
}
actualizador.sondear()
DispatchQueue.main.asyncAfter(deadline: .now() + 25) { print("SIN RESPUESTA"); exit(2) }
app.run()
