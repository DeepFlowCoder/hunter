// Mis portales, the window's side: the only code that ever holds a portal's password. A password reaches this file from the
// form of Hunter's own page (the main window's `portales` message) or from a generated one, and leaves it only for
// `security`'s standard input (a Keychain item of Hunter's own, named by the portal's host, its account the email) or as an
// argument of the pinned sign-in script run in a content world of its own. It never goes on a command line, into a file, a
// log, a reply to Hunter's server or the page's world. The Keychain holds the base64 of the password, so `security -i` never
// meets a space or a quote. Every change to an item goes through `cola`, one at a time.
import AppKit
import CryptoKit
import Foundation
import LocalAuthentication
import Security

enum Portales {
    /// What the harness replaces: the tool that reads and writes the Keychain.
    static var seguridad = "/usr/bin/security"
    /// The SHA-256 of tooling/entrar_ventana.js this window runs with a password: the server hands the text out, but only
    /// this exact text is ever given one (tests/test_enviar_estatico.py keeps it equal to the file).
    static let huellaDelGuion = "13c4f9c47141d27fd99145d1df3640ff0adf2035cc2c9532597714bd6c22d74e"
    static func guionFijo(_ texto: String) -> Bool {
        SHA256.hash(data: Data(texto.utf8)).map { String(format: "%02x", $0) }.joined() == huellaDelGuion
    }
    /// One change to the Keychain at a time, whichever window asked.
    static let cola = DispatchQueue(label: "hunter.portales.llavero")
    /// Whether the login Keychain is unlocked: a locked one would raise a dialog of its own, which Hunter never triggers.
    static var desbloqueado: () -> Bool = {
        var llavero: SecKeychain?
        var estado = SecKeychainStatus(0)
        guard SecKeychainCopyDefault(&llavero) == errSecSuccess, let l = llavero, SecKeychainGetStatus(l, &estado) == errSecSuccess else { return false }
        return estado & SecKeychainStatus(kSecUnlockStateStatus) != 0
    }
    /// The Keychain service of an item of Hunter's own, so that no other program's item for the same host is ever read or changed.
    static func servicio(_ host: String) -> String { "hunter.portal.\(host)" }
    /// Asks the person for their fingerprint, and only that: without a sensor, or when it is cancelled, the answer is no and nothing
    /// is read (the Mac's password is never a way in). `fin` runs on the main queue. The harness answers without a prompt.
    static var autenticar: (_ motivo: String, _ fin: @escaping (Bool) -> Void) -> Void = { motivo, fin in
        let contexto = LAContext()
        var error: NSError?
        guard contexto.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error) else { fin(false); return }
        contexto.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: motivo) { ok, _ in DispatchQueue.main.async { fin(ok) } }
    }

    /// The person's yes to Hunter making a password for a create-account page; the harness answers without a dialog.
    static var confirmarCreacion: (_ host: String) -> Bool = { host in
        let a = NSAlert()
        a.messageText = "¿Crear una contraseña para \(host)?"
        a.informativeText = "Hunter inventa una contraseña que cumple las reglas de la página, la guarda primero en el Llavero de tu Mac y la escribe en los dos campos. Crear la cuenta, aceptar los términos y confirmar el correo son cosa tuya."
        a.addButton(withTitle: "Crear y escribir")
        a.addButton(withTitle: "No")
        return a.runModal() == .alertFirstButtonReturn
    }

    static func hostValido(_ texto: String) -> String? {
        var crudo = texto.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if crudo.contains("://") {
            guard let partes = URLComponents(string: crudo), partes.scheme == "https", partes.user == nil, partes.password == nil,
                  partes.port == nil || partes.port == 443, let h = partes.host else { return nil }
            crudo = h
        }
        while crudo.hasSuffix(".") { crudo.removeLast() }
        let letras = Set("abcdefghijklmnopqrstuvwxyz0123456789-.")
        let etiquetas = crudo.split(separator: ".", omittingEmptySubsequences: false)
        guard crudo.count >= 4, crudo.count <= 253, etiquetas.count >= 2, crudo.allSatisfy({ letras.contains($0) }),
              etiquetas.allSatisfy({ !$0.isEmpty && $0.count <= 63 && !$0.hasPrefix("-") && !$0.hasSuffix("-") }),
              crudo != "linkedin.com", !crudo.hasSuffix(".linkedin.com"),
              crudo.contains(where: { $0.isLetter }) else { return nil }
        return crudo
    }

    static func cuentaValida(_ texto: String) -> String? {
        let t = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        let permitidos = Set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-@")
        let partes = t.split(separator: "@", omittingEmptySubsequences: false)
        guard t.count <= 200, partes.count == 2, !partes[0].isEmpty, partes[1].contains("."), t.allSatisfy({ permitidos.contains($0) }) else { return nil }
        return t
    }

    /// One program run, its standard input given whole, its output read whole; nil when it did not start or outran `limite`.
    static func correr(_ ejecutable: String, _ argumentos: [String], entrada: Data? = nil, limite: TimeInterval = 15) -> (estado: Int32, salida: String)? {
        let proceso = Process()
        proceso.executableURL = URL(fileURLWithPath: ejecutable)
        proceso.arguments = argumentos
        let salida = Pipe()
        proceso.standardOutput = salida
        proceso.standardError = FileHandle.nullDevice
        let tuberia = Pipe()
        proceso.standardInput = entrada == nil ? FileHandle.nullDevice : tuberia
        guard (try? proceso.run()) != nil else { return nil }
        if let entrada = entrada {
            tuberia.fileHandleForWriting.write(entrada)
            try? tuberia.fileHandleForWriting.close()
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + limite) { if proceso.isRunning { proceso.terminate() } }
        let datos = salida.fileHandleForReading.readDataToEndOfFile()
        proceso.waitUntilExit()
        guard proceso.terminationReason == .exit else { return nil }
        return (proceso.terminationStatus, String(decoding: datos, as: UTF8.self))
    }

    // MARK: the Keychain, through the system tool that made every other Hunter item. Call these on `cola` (off the main thread).

    private static func clean(_ host: String, _ cuenta: String) -> (String, String)? {
        guard let h = hostValido(host), h == host, let c = cuentaValida(cuenta), c == cuenta else { return nil }
        return (h, c)
    }

    /// Touch ID for one read, asked from the Keychain queue (never the main thread): true only when the person gave it.
    static func pedirPermiso(_ motivo: String) -> Bool {
        final class Caja: @unchecked Sendable { var ok = false }
        let caja = Caja(), espera = DispatchSemaphore(value: 0)
        DispatchQueue.main.async { autenticar(motivo) { r in caja.ok = r; espera.signal() } }
        espera.wait()
        return caja.ok
    }

    /// `verificar` reads the value back, and each such read asks Touch ID right before it; without it the tool's yes and the
    /// item's presence are what counts.
    private static func escribir(_ h: String, _ c: String, _ clave: String, verificar: Bool = false) -> Bool {
        let valor = Data(clave.utf8).base64EncodedString()
        let orden = "add-generic-password -U -s \"\(servicio(h))\" -a \"\(c)\" -l \"\(h)\" -j \"Hunter\" -w \"\(valor)\"\n"
        guard orden.utf8.count < 4000, let r = correr(seguridad, ["-i"], entrada: Data(orden.utf8)), r.estado == 0 else { return false }
        if verificar { return pedirPermiso("Hunter va a comprobar la contraseña guardada de \(h).") && leer(host: h, cuenta: c) == clave }
        return existe(host: h, cuenta: c) == .presente
    }

    enum Presencia { case presente, ausente, incierta }

    /// Whether Hunter's item for this portal and email exists; its value is not read. Only the tool's «not found» (44) is
    /// absence: a locked Keychain, a timeout or any other answer is «incierta».
    static func existe(host: String, cuenta: String) -> Presencia {
        guard let (h, c) = clean(host, cuenta), desbloqueado(),
              let r = correr(seguridad, ["find-generic-password", "-s", servicio(h), "-a", c]) else { return .incierta }
        if r.estado == 0 { return .presente }
        return r.estado == 44 ? .ausente : .incierta
    }

    static func leer(host: String, cuenta: String) -> String? {
        guard let (h, c) = clean(host, cuenta), desbloqueado(),
              let r = correr(seguridad, ["find-generic-password", "-s", servicio(h), "-a", c, "-w"]), r.estado == 0,
              let datos = Data(base64Encoded: r.salida.trimmingCharacters(in: .whitespacesAndNewlines)),
              let clave = String(data: datos, encoding: .utf8), !clave.isEmpty else { return nil }
        return clave
    }

    /// True only when the Keychain confirmed the item is absent afterwards (one that was never there counts); false when it is
    /// still there or the Keychain could not answer.
    @discardableResult
    static func borrar(host: String, cuenta: String) -> Bool {
        guard let (h, c) = clean(host, cuenta), desbloqueado() else { return false }
        switch existe(host: h, cuenta: c) {
        case .ausente: return true
        case .incierta: return false
        case .presente: break
        }
        guard let r = correr(seguridad, ["delete-generic-password", "-s", servicio(h), "-a", c]), r.estado == 0 else { return false }
        return existe(host: h, cuenta: c) == .ausente
    }

    /// Every item of Hunter's own for this host, whatever its email (a replacement that could not remove the old email leaves two):
    /// true only when the Keychain confirmed that none is left.
    static func borrarTodos(host: String) -> Bool {
        guard let h = hostValido(host), h == host, desbloqueado() else { return false }
        for _ in 0..<6 {
            guard let r = correr(seguridad, ["find-generic-password", "-s", servicio(h)]) else { return false }
            if r.estado == 44 { return true }
            guard r.estado == 0, let d = correr(seguridad, ["delete-generic-password", "-s", servicio(h)]), d.estado == 0 else { return false }
        }
        return false
    }

    /// What a save changed, so that it can be confirmed or undone until Hunter's list has noted it.
    struct Cambio {
        let host: String, cuenta: String
        let antes: String?          // the value the same email had
        let otraCuenta: String?     // the email it replaces, when the person changed it
        let verificado: Bool        // Touch ID was given, so what is written (and restored) is read back
    }

    /// What one save came to: the change, or nil with whether the previous value could not be confirmed back. The certainty
    /// belongs to this save alone.
    struct Guardado { let cambio: Cambio?; let incierta: Bool }

    /// Saves and verifies the item; `cambio` is nil (with the old pair kept or restored, or `incierta` when that could not be confirmed) when the value was not kept. Its
    /// first read is of the item already there (to restore it), under the Touch ID the caller just asked for; when `autorizado`,
    /// the read-back of what was written and of a restoration each ask Touch ID again right before they read. An item that
    /// cannot be read, or whose presence is uncertain, is never overwritten.
    static func guardar(host: String, cuenta: String, clave: String, anterior: String? = nil, autorizado: Bool = false) -> Guardado {
        guard let (h, c) = clean(host, cuenta), !clave.isEmpty, clave.utf8.count <= 1000, desbloqueado() else { return Guardado(cambio: nil, incierta: false) }
        var antes: String? = nil
        switch existe(host: h, cuenta: c) {
        case .ausente: break
        case .incierta: return Guardado(cambio: nil, incierta: false)
        case .presente:
            guard autorizado, let previo = leer(host: h, cuenta: c) else { return Guardado(cambio: nil, incierta: false) }
            antes = previo
        }
        var otra: String? = nil
        if let a = anterior, a != c, let valida = cuentaValida(a), valida == a { otra = a }
        guard escribir(h, c, clave, verificar: autorizado) else {
            let vuelto = antes.map { escribir(h, c, $0, verificar: true) } ?? borrar(host: h, cuenta: c)
            return Guardado(cambio: nil, incierta: !vuelto)
        }
        return Guardado(cambio: Cambio(host: h, cuenta: c, antes: antes, otraCuenta: otra, verificado: autorizado), incierta: false)
    }

    /// The server noted the save: the item of an email the person replaced goes, and only a verified removal is success.
    static func confirmar(_ cambio: Cambio) -> Bool {
        guard let otra = cambio.otraCuenta else { return true }
        return borrar(host: cambio.host, cuenta: otra)
    }

    /// The save could not be noted: the Keychain goes back to what it held; false when it could not.
    @discardableResult
    static func deshacer(_ cambio: Cambio) -> Bool {
        if let previo = cambio.antes { return escribir(cambio.host, cambio.cuenta, previo, verificar: cambio.verificado) }
        return borrar(host: cambio.host, cuenta: cambio.cuenta)
    }

    /// One change of a portal at a time across the window: Guardar, Reemplazar, Olvidar and a new account of the same host
    /// wait for each other until the Keychain and Hunter's list agree. Main thread only.
    static var ocupados = Set<String>()
    static func ocupar(_ host: String) -> Bool { ocupados.insert(host).inserted }
    static func soltar(_ host: String) { ocupados.remove(host) }
}
