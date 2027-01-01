// Mis portales, the window's side: the only code that ever holds a portal's password. A password reaches this file from the
// form of Hunter's own page (the main window's `portales` message) or from the password the person's 1Password gives at
// sign-in, and leaves it only for `security`'s standard input (the Keychain item named by the host, its account the email) or
// as an argument of a script run in the form window's own content world. It never goes on a command line, into a file, a log,
// a reply to Hunter's server or the page's world. The Keychain holds the base64 of the password, so `security -i` never meets a
// space or a quote.
import AppKit
import Foundation
import LocalAuthentication

enum Portales {
    /// What the harness replaces: the tool that reads and writes the Keychain and the one that reads 1Password.
    static var seguridad = "/usr/bin/security"
    static var onePassword: String? = ["/opt/homebrew/bin/op", "/usr/local/bin/op"].first { FileManager.default.isExecutableFile(atPath: $0) }
    /// Asks the person for their Touch ID (or their Mac's password); `fin` runs on the main queue. The harness answers without a prompt.
    static var autenticar: (_ motivo: String, _ fin: @escaping (Bool) -> Void) -> Void = { motivo, fin in
        let contexto = LAContext()
        var error: NSError?
        guard contexto.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else { fin(false); return }
        contexto.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: motivo) { ok, _ in DispatchQueue.main.async { fin(ok) } }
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

    // MARK: the Keychain, through the system tool that made every other Hunter item

    /// Writes the item and reads it back; a write that did not keep the value is removed and reported as failed.
    static func guardar(host: String, cuenta: String, clave: String) -> Bool {
        guard let h = hostValido(host), h == host, let c = cuentaValida(cuenta), c == cuenta, !clave.isEmpty, clave.utf8.count <= 1000 else { return false }
        let valor = Data(clave.utf8).base64EncodedString()
        let orden = "add-generic-password -U -s \"\(h)\" -a \"\(c)\" -l \"\(h)\" -j \"Hunter\" -w \"\(valor)\"\n"
        guard orden.utf8.count < 4000, let r = correr(seguridad, ["-i"], entrada: Data(orden.utf8)), r.estado == 0 else { return false }
        if leer(host: h, cuenta: c) == clave { return true }
        _ = borrar(host: h, cuenta: c)
        return false
    }

    static func leer(host: String, cuenta: String) -> String? {
        guard let h = hostValido(host), h == host, let c = cuentaValida(cuenta), c == cuenta,
              let r = correr(seguridad, ["find-generic-password", "-s", h, "-a", c, "-w"]), r.estado == 0,
              let datos = Data(base64Encoded: r.salida.trimmingCharacters(in: .whitespacesAndNewlines)),
              let clave = String(data: datos, encoding: .utf8), !clave.isEmpty else { return nil }
        return clave
    }

    @discardableResult
    static func borrar(host: String, cuenta: String) -> Bool {
        guard let h = hostValido(host), let c = cuentaValida(cuenta),
              let r = correr(seguridad, ["delete-generic-password", "-s", h, "-a", c]) else { return false }
        return r.estado == 0
    }

    // MARK: 1Password: the reference is no secret; the value is read into memory for the one sign-in

    static func referenciaValida(_ texto: String) -> Bool {
        let permitidos = Set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ._-")
        guard texto.hasPrefix("op://") else { return false }
        let partes = texto.dropFirst(5).split(separator: "/", omittingEmptySubsequences: false)
        return partes.count == 3 && partes.allSatisfy { !$0.isEmpty && $0.count <= 80 && $0.allSatisfy { permitidos.contains($0) } }
    }

    static func leerDe1Password(referencia: String) -> String? {
        guard referenciaValida(referencia), let op = onePassword, let r = correr(op, ["read", "--no-newline", referencia], limite: 60),
              r.estado == 0, !r.salida.isEmpty else { return nil }
        return r.salida
    }
}
