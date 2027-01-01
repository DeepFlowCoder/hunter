// The form window's sign-in to a company's portal (docs/prellenado.md «Mis portales»). The page's top frame says a sign-in view
// shows; this file then asks Hunter's server whether that exact https host is the opened role's own company site (it is told the
// host and nothing of the page's address), and runs the sign-in script in a content world of its own:
//   1. «leer» (no secret) says what the page is.
//   2. A saved portal's sign-in page: the person's Touch ID, then the password from the Keychain as an argument of «entrar»,
//      which types it and presses that form's Sign In once. The host is paused on the server BEFORE the press, so nothing
//      ever presses twice, whatever the outcome. Any other kind of page is left alone.
//   3. A create-account page of a portal with nothing saved: the person says yes to a generated password; it is saved
//      in the Keychain FIRST, and only then written in both fields. Nothing else is pressed.
// Hunter's server is told the host and an outcome word, never a value; a password is never put into a string of JavaScript
// or into the page's world; only the script whose SHA-256 is pinned in Portales.swift ever receives one; and the attempt
// is checked again, after every wait, against the open window, the page's own origin and the server.
import AppKit
import WebKit

extension VentanaFormulario {
    /// The content world of the sign-in script: no other script of this window, and none Hunter's server supplies, shares it.
    static let mundoEntrar = WKContentWorld.world(name: "hunter-entrar")

    func tratarEntrada(_ m: WKScriptMessage, _ responder: @escaping (Any?, String?) -> Void) {
        let callar: [String: Any] = ["ok": false, "quiet": true]
        // The host and scheme are those of the address Hunter's server is told (the harness maps its loopback pages onto an employer's).
        guard !cerrada, m.frameInfo.isMainFrame, let real = web.url, permitir(real) else { responder(callar, nil); return }
        let pagina = direccionAlServidor(real)
        guard pagina.scheme == "https", pagina.port == nil || pagina.port == 443, let host = pagina.host?.lowercased(), Portales.hostValido(host) == host else { responder(callar, nil); return }
        let cargaPedida = carga
        // Only the portal's identity leaves: never the path or query of a sign-in address, which can carry tokens.
        let pedido: [String: Any] = ["key": clave, "load": cargaPedida, "url": "https://\(host)/", "main": true, "paso": "pedir"]
        servidor.pedir("/llenar/ventana/entrar", pedido) { [weak self] estado, json in
            guard let self = self, estado == 200, json["host"] as? String == host, let guion = json["script"] as? String,
                  Portales.guionFijo(guion) else { responder(callar, nil); return }
            let situacion = json["estado"] as? String ?? "pausada"
            self.correrEntrada(guion, m.frameInfo, ["modo": "leer", "clave": NSNull(), "cuenta": NSNull()]) { leida in
                guard self.vigente(host, cargaPedida, m.frameInfo) else { self.terminarEntrada("nada", cargaPedida, responder); return }
                let tipo = leida?["tipo"] as? String ?? "ninguno"
                switch tipo {
                case "entrar" where situacion == "disponible":
                    self.entrarConClave(host: host, cuenta: json["cuenta"] as? String ?? "", guion: guion, marco: m.frameInfo, cargaPedida, responder)
                case "crear" where situacion == "ausente":
                    self.crearCuenta(host: host, leida: leida ?? [:], guion: guion, marco: m.frameInfo, cargaPedida, responder)
                case "captcha", "codigo", "dos_pasos", "cuenta_incierta", "sin_boton", "error":
                    self.terminarEntrada(situacion == "disponible" ? tipo : "nada", cargaPedida, responder)
                default:
                    self.terminarEntrada("nada", cargaPedida, responder)
                }
            }
        }
    }

    /// The attempt is still the one asked about: the window open, the same load, the top page https on exactly the saved host,
    /// and the frame that would receive the password of that very origin.
    private func vigente(_ host: String, _ cargaPedida: String, _ marco: WKFrameInfo) -> Bool {
        guard !cerrada, carga == cargaPedida, let real = web.url else { return false }
        let mapeada = direccionAlServidor(real)
        let o = marco.securityOrigin
        let misma = o.protocol == real.scheme && o.host == real.host && (o.port != 0 ? o.port : (o.protocol == "https" ? 443 : 80)) == (real.port ?? (real.scheme == "https" ? 443 : 80))
        return marco.isMainFrame && misma && mapeada.scheme == "https" && (mapeada.port == nil || mapeada.port == 443) && mapeada.host?.lowercased() == host
    }

    private func correrEntrada(_ guion: String, _ marco: WKFrameInfo, _ argumentos: [String: Any], _ fin: @escaping ([String: Any]?) -> Void) {
        web.callAsyncJavaScript(guion, arguments: argumentos, in: marco, in: VentanaFormulario.mundoEntrar) { resultado in
            if case .success(let valor) = resultado { fin(valor as? [String: Any]) } else { fin(nil) }
        }
    }

    /// The outcome goes to Hunter's server (one line in its use list) and its one line of words comes back for the page. When the
    /// portal has already moved to another page, the line is shown on the page the window shows now, without pressing anything.
    private func terminarEntrada(_ resultado: String, _ cargaPedida: String, _ responder: @escaping (Any?, String?) -> Void) {
        let pedido: [String: Any] = ["key": clave, "load": cargaPedida, "main": true, "paso": "resultado", "outcome": resultado]
        servidor.pedir("/llenar/ventana/entrar", pedido) { estado, json in
            // A server that does not answer leaves the person a fixed line of the window's own (nothing was typed or pressed again).
            let linea = estado == 200 ? ((json["line"] as? String) ?? "")
                : (resultado == "nada" ? "" : "Hunter no pudo registrar lo que pasó con ese portal y no lo intenta de nuevo: revisa la página y entra tú.")
            responder(!linea.isEmpty || estado == 200 ? ["ok": true, "line": linea] : ["ok": false, "quiet": true], nil)
            // The line waits for the page the window shows next (every load tries it), whether or not that page has loaded yet.
            guard !linea.isEmpty else { return }
            // The window keeps the attempt's line from now on, so a page that goes on at any later moment (every finished load
            // tries it) still shows it once; while the asking page stays, only the page's own answer shows it.
            self.avisoPendiente = linea
            if self.carga != cargaPedida { self.mostrarTrasNavegar(0) }
        }
    }

    /// Tries to show the waiting line on the current page; the page's own bridge takes it once it exists. Called after a delay and
    /// again by every finished load (`mostrarAvisoPendiente`), so a line is kept until a page has shown it.
    func mostrarTrasNavegar(_ intento: Int) {
        let esperas: [Double] = [0.8, 2.5, 5.0]
        guard !cerrada, avisoPendiente != nil, intento < esperas.count else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + esperas[intento]) { [weak self] in
            guard let self = self else { return }
            self.mostrarAvisoPendiente()
            self.mostrarTrasNavegar(intento + 1)
        }
    }

    func mostrarAvisoPendiente() {
        guard !cerrada, let linea = avisoPendiente,
              let datos = try? JSONSerialization.data(withJSONObject: linea, options: [.fragmentsAllowed]),
              let literal = String(data: datos, encoding: .utf8) else { return }
        let guion = "(globalThis.HunterPuente && globalThis.HunterPuente.result) ? (globalThis.HunterPuente.result(\(literal)), true) : false"
        web.evaluateJavaScript(guion, in: nil, in: VentanaFormulario.mundo) { [weak self] resultado in
            if case .success(let valor) = resultado, (valor as? Bool) == true, self?.avisoPendiente == linea { self?.avisoPendiente = nil }
        }
    }

    /// Asks the server for its last yes before anything is typed or saved; it pauses the host when it says yes.
    /// `fin` gets the server's status and whether the door itself named the refusal as a withdrawal (the password was forgotten,
    /// replaced or paused since the look); any other refusal (an expired pass), no answer or a 5xx only says the yes could not be confirmed.
    private func reservar(_ host: String, _ cuenta: String, _ operacion: String, _ cargaPedida: String, _ fin: @escaping (Int, Bool) -> Void) {
        let pedido: [String: Any] = ["key": clave, "load": cargaPedida, "url": "https://\(host)/", "main": true, "paso": "reservar", "cuenta": cuenta, "op": operacion]
        servidor.pedir("/llenar/ventana/entrar", pedido) { estado, json in fin(estado, json["retirada"] as? Bool == true) }
    }

    private func entrarConClave(host: String, cuenta: String, guion: String, marco: WKFrameInfo, _ cargaPedida: String,
                                _ responder: @escaping (Any?, String?) -> Void) {
        guard Portales.cuentaValida(cuenta) != nil else { terminarEntrada("nada", cargaPedida, responder); return }
        Portales.autenticar("Hunter va a escribir tu contraseña de \(host) en su página de inicio de sesión.") { [weak self] ok in
            guard let self = self else { responder(["ok": false, "quiet": true], nil); return }
            guard ok else { self.terminarEntrada("cancelado", cargaPedida, responder); return }
            guard self.vigente(host, cargaPedida, marco) else { self.terminarEntrada("nada", cargaPedida, responder); return }
            Portales.cola.async {
                let clave = Portales.leer(host: host, cuenta: cuenta)
                DispatchQueue.main.async {
                    guard let clave = clave else { self.terminarEntrada("llavero", cargaPedida, responder); return }
                    guard self.vigente(host, cargaPedida, marco) else { self.terminarEntrada("nada", cargaPedida, responder); return }
                    self.reservar(host, cuenta, "entrar", cargaPedida) { estadoReserva, retirada in
                        // A checked refusal means the password was forgotten or replaced meanwhile; no answer at all proves nothing
                        // about that. Either way the person is told, and nothing is typed or pressed.
                        guard estadoReserva == 200 else { self.terminarEntrada(retirada ? "retirada" : "sin_permiso", cargaPedida, responder); return }
                        guard self.vigente(host, cargaPedida, marco) else { self.terminarEntrada("nada", cargaPedida, responder); return }
                        self.correrEntrada(guion, marco, ["modo": "entrar", "clave": clave, "cuenta": cuenta]) { respuesta in
                            // A page that left by itself after the press ended the script: that is a page that went on, not a failure.
                            let palabra = (respuesta?["resultado"] as? String) ?? (self.carga != cargaPedida ? "siguio" : "sin_respuesta")
                            self.terminarEntrada(palabra, cargaPedida, responder)
                        }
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
        // One change of this portal at a time, shared with Mis portales; held until the Keychain and the list agree.
        guard Portales.ocupar(host) else { terminarEntrada("nada", cargaPedida, responder); return }
        func fin(_ palabra: String) { Portales.soltar(host); terminarEntrada(palabra, cargaPedida, responder) }
        correrEntrada(guion, marco, ["modo": "proponer", "clave": NSNull(), "cuenta": NSNull()]) { [weak self] propuesta in
            guard let self = self, let nueva = propuesta?["clave"] as? String, !nueva.isEmpty,
                  (propuesta?["cuenta"] as? String)?.lowercased() == cuenta.lowercased(), self.vigente(host, cargaPedida, marco) else {
                fin("no_creada")
                return
            }
            // The page is still offering this very account with rules the password meets, before it is saved and again before it is typed.
            self.correrEntrada(guion, marco, ["modo": "comprobar", "clave": nueva, "cuenta": cuenta]) { vista in
                guard vista?["resultado"] as? String == "ok", self.vigente(host, cargaPedida, marco) else { fin("no_creada"); return }
                // The person is asked only once there is a password the page's rules are known to accept.
                guard !self.enSegundoPlano, Portales.confirmarCreacion(host) else { fin("no_creada"); return }
                guard self.vigente(host, cargaPedida, marco) else { fin("nada"); return }
                // Saved first: if the server no longer says yes, the Keychain refuses, or Hunter cannot note it, nothing is typed.
                self.reservar(host, cuenta, "crear", cargaPedida) { estadoReserva, _ in
                    guard estadoReserva == 200 else { fin("nada"); return }
                    // The permission and the reservation took time: the page must still offer this very account with rules this
                    // password meets, right before anything is written to the Keychain.
                    guard self.vigente(host, cargaPedida, marco) else { fin("no_creada"); return }
                    self.correrEntrada(guion, marco, ["modo": "comprobar", "clave": nueva, "cuenta": cuenta]) { otra in
                    guard otra?["resultado"] as? String == "ok", self.vigente(host, cargaPedida, marco) else { fin("no_creada"); return }
                    Portales.cola.async {
                        let guardado = Portales.guardar(host: host, cuenta: cuenta, clave: nueva)
                        let cambio = guardado.cambio
                        DispatchQueue.main.async {
                            // A write whose clean-up could not be confirmed leaves an item that only the portal's own «Olvidar» can clear.
                            guard let cambio = cambio else { fin(guardado.incierta ? "no_deshecha" : "no_guardada"); return }
                            // Both halves of the pair, the Keychain item and the list entry, go together and are checked.
                            let deshacerTodo = { (palabra: String) in
                                Portales.cola.async {
                                    let quitada = Portales.deshacer(cambio)
                                    DispatchQueue.main.async {
                                        // The entry is the way back to an item that is still there: it goes only once the item's absence is confirmed.
                                        guard quitada else { fin("no_deshecha"); return }
                                        self.servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": host]) { estado, _ in
                                            fin(estado == 200 ? palabra : "no_deshecha")
                                        }
                                    }
                                }
                            }
                            self.servidor.pedir("/llenar/ventana/portal", ["accion": "guardada", "host": host, "cuenta": cuenta]) { estado, _ in
                                guard estado == 200, self.vigente(host, cargaPedida, marco) else {
                                    deshacerTodo(estado == 200 ? "nada" : "no_guardada")
                                    return
                                }
                                self.correrEntrada(guion, marco, ["modo": "poner", "clave": nueva, "cuenta": cuenta]) { puesta in
                                    switch puesta?["resultado"] as? String {
                                    case "creada": fin("creada")
                                    // A field already holds the password: the item and the entry stay (the way back), and the line says so.
                                    case "parcial": fin("alta_parcial")
                                    // A lost answer, or a page that changed after both fields were written, proves nothing about what
                                    // each holds now: both halves stay and the line says it is unknown.
                                    case nil, "incierta": fin("alta_incierta")
                                    default: deshacerTodo("no_creada")
                                    }
                                }
                            }
                        }
                    }
                    }
                }
            }
        }
    }
}
