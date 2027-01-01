// The form window's sign-in to a company's portal (docs/prellenado.md «Mis portales»). The page's top frame says a password field
// shows; this file then asks Hunter's server whether that exact https host is the opened role's own, and runs the sign-in
// script Hunter's server hands back (tooling/entrar_ventana.js) in the window's content world:
//   1. «leer» (no secret) says what the page is.
//   2. A saved portal's sign-in page: the person's Touch ID, then the password from the Keychain (or 1Password) as an argument
//      of «entrar», which types it and presses that form's Sign In once. Any other kind of page is left alone.
//   3. A create-account page of a portal with no saved password: the person says yes to a generated one; it is saved
//      in the Keychain FIRST, and only then written in both fields. Nothing else is pressed.
// Hunter's server is told the host and an outcome word, never a value; a password is never put into a string of JavaScript
// or into the page's world, and a page that moved on while the person was asked is never typed into.
import AppKit
import WebKit

extension VentanaFormulario {
    func tratarEntrada(_ m: WKScriptMessage, _ responder: @escaping (Any?, String?) -> Void) {
        let callar: [String: Any] = ["ok": false, "quiet": true]
        // The host and scheme are those of the address Hunter's server is told (the harness maps its loopback pages onto an employer's).
        guard m.frameInfo.isMainFrame, let real = web.url, permitir(real) else { responder(callar, nil); return }
        let pagina = direccionAlServidor(real)
        guard pagina.scheme == "https", let host = pagina.host?.lowercased(), Portales.hostValido(host) == host else { responder(callar, nil); return }
        let cargaPedida = carga
        let pedido: [String: Any] = ["key": clave, "load": cargaPedida, "url": sinFragmento(direccionAlServidor(pagina)), "main": true, "paso": "pedir"]
        servidor.pedir("/llenar/ventana/entrar", pedido) { [weak self] estado, json in
            guard let self = self, estado == 200, json["host"] as? String == host, let guion = json["script"] as? String else { responder(callar, nil); return }
            let guardada = json["guardada"] as? Bool == true
            self.correrEntrada(guion, m.frameInfo, ["modo": "leer", "clave": NSNull(), "cuenta": NSNull()]) { leida in
                guard self.carga == cargaPedida else { self.terminarEntrada("nada", cargaPedida, responder); return }
                let tipo = leida?["tipo"] as? String ?? "ninguno"
                switch tipo {
                case "entrar" where guardada:
                    self.entrarConClave(host: host, json: json, guion: guion, marco: m.frameInfo, cargaPedida, responder)
                case "crear" where !guardada:
                    self.crearCuenta(host: host, leida: leida ?? [:], guion: guion, marco: m.frameInfo, cargaPedida, responder)
                case "captcha", "codigo", "dos_pasos", "sin_boton":
                    self.terminarEntrada(guardada ? tipo : "nada", cargaPedida, responder)
                default:
                    self.terminarEntrada("nada", cargaPedida, responder)
                }
            }
        }
    }

    /// The page is still the one asked about: the same load, https, and exactly the saved host.
    private func sigueIgual(_ host: String, _ cargaPedida: String) -> Bool {
        guard carga == cargaPedida, let real = web.url else { return false }
        let mapeada = direccionAlServidor(real)
        return mapeada.scheme == "https" && mapeada.host?.lowercased() == host
    }

    private func correrEntrada(_ guion: String, _ marco: WKFrameInfo, _ argumentos: [String: Any], _ fin: @escaping ([String: Any]?) -> Void) {
        web.callAsyncJavaScript(guion, arguments: argumentos, in: marco, in: VentanaFormulario.mundo) { resultado in
            if case .success(let valor) = resultado { fin(valor as? [String: Any]) } else { fin(nil) }
        }
    }

    /// The outcome goes to Hunter's server (one line in its use list) and its one line of words comes back for the page.
    private func terminarEntrada(_ resultado: String, _ cargaPedida: String, _ responder: @escaping (Any?, String?) -> Void) {
        let pedido: [String: Any] = ["key": clave, "load": cargaPedida, "main": true, "paso": "resultado", "outcome": resultado]
        servidor.pedir("/llenar/ventana/entrar", pedido) { estado, json in
            responder(estado == 200 ? ["ok": true, "line": (json["line"] as? String) ?? ""] : ["ok": false, "quiet": true], nil)
        }
    }

    private func entrarConClave(host: String, json: [String: Any], guion: String, marco: WKFrameInfo, _ cargaPedida: String,
                                _ responder: @escaping (Any?, String?) -> Void) {
        let metodo = json["metodo"] as? String ?? ""
        let cuenta = json["cuenta"] as? String ?? ""
        let referencia = json["ref"] as? String ?? ""
        Portales.autenticar("Hunter va a escribir tu contraseña de \(host) en su página de inicio de sesión.") { [weak self] ok in
            guard let self = self else { responder(["ok": false, "quiet": true], nil); return }
            guard ok else { self.terminarEntrada("cancelado", cargaPedida, responder); return }
            guard self.sigueIgual(host, cargaPedida) else { self.terminarEntrada("nada", cargaPedida, responder); return }
            DispatchQueue.global().async {
                let clave = metodo == "1password" ? Portales.leerDe1Password(referencia: referencia)
                                                  : (Portales.cuentaValida(cuenta) != nil ? Portales.leer(host: host, cuenta: cuenta) : nil)
                DispatchQueue.main.async {
                    guard let clave = clave else { self.terminarEntrada(metodo == "1password" ? "op" : "llavero", cargaPedida, responder); return }
                    guard self.sigueIgual(host, cargaPedida) else { self.terminarEntrada("nada", cargaPedida, responder); return }
                    self.correrEntrada(guion, marco, ["modo": "entrar", "clave": clave, "cuenta": cuenta]) { respuesta in
                        // A page that left by itself after the press ended the script: that is a page that went on, not a failure.
                        let palabra = (respuesta?["resultado"] as? String) ?? (self.carga != cargaPedida ? "siguio" : "sin_respuesta")
                        self.terminarEntrada(palabra, cargaPedida, responder)
                    }
                }
            }
        }
    }

    private func crearCuenta(host: String, leida: [String: Any], guion: String, marco: WKFrameInfo, _ cargaPedida: String,
                             _ responder: @escaping (Any?, String?) -> Void) {
        guard let cuenta = Portales.cuentaValida((leida["correo"] as? String) ?? "") else {
            terminarEntrada("nada", cargaPedida, responder)  // the email is the person's to type first; nothing is offered without it
            return
        }
        guard Portales.confirmarCreacion(host) else { terminarEntrada("no_creada", cargaPedida, responder); return }
        guard sigueIgual(host, cargaPedida) else { terminarEntrada("nada", cargaPedida, responder); return }
        correrEntrada(guion, marco, ["modo": "proponer", "clave": NSNull(), "cuenta": NSNull()]) { [weak self] propuesta in
            guard let self = self, let nueva = propuesta?["clave"] as? String, !nueva.isEmpty else {
                self?.terminarEntrada("no_creada", cargaPedida, responder)
                return
            }
            // Saved first: if the Keychain refuses, or Hunter cannot note it, nothing is typed.
            DispatchQueue.global().async {
                let guardada = Portales.guardar(host: host, cuenta: cuenta, clave: nueva)
                DispatchQueue.main.async {
                    guard guardada else { self.terminarEntrada("no_guardada", cargaPedida, responder); return }
                    self.servidor.pedir("/llenar/ventana/portal", ["accion": "guardada", "host": host, "cuenta": cuenta]) { estado, _ in
                        guard estado == 200, self.sigueIgual(host, cargaPedida) else {
                            Portales.borrar(host: host, cuenta: cuenta)
                            self.terminarEntrada(estado == 200 ? "nada" : "no_guardada", cargaPedida, responder)
                            return
                        }
                        self.correrEntrada(guion, marco, ["modo": "poner", "clave": nueva, "cuenta": cuenta]) { puesta in
                            if puesta?["resultado"] as? String == "creada" {
                                self.terminarEntrada("creada", cargaPedida, responder)
                            } else {
                                Portales.borrar(host: host, cuenta: cuenta)
                                self.servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": host]) { _, _ in }
                                self.terminarEntrada("no_creada", cargaPedida, responder)
                            }
                        }
                    }
                }
            }
        }
    }
}
