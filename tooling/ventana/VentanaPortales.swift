// «Mis portales» in Hunter's own window (tooling/portales_ui.py): the page's form hands the password to this handler, which is
// the only place it is written or deleted. The page never gets it back, Hunter's server is told the host and the email only
// (`/llenar/ventana/portal`), and the page is told one fixed sentence. The list the page draws comes through the same door, so
// no other client of Hunter's server ever receives it. The form window reads the password later (FormularioEntrar.swift).
import AppKit
import WebKit

extension Ventana {
    /// Only the main frame of Hunter's own Mis datos page may ask: the page's exact origin and path, not a navigation policy.
    private func esMisPortales(_ m: WKScriptMessage) -> Bool {
        guard mostrando == nil, m.frameInfo.isMainFrame, m.webView === web, let base = inicio, let url = m.frameInfo.request.url,
              url.scheme == base.scheme, url.host == base.host, url.port == base.port, url.path == "/prellenado" else { return false }
        let o = m.frameInfo.securityOrigin
        return o.protocol == base.scheme && o.host == base.host && o.port == (base.port ?? 0)
    }

    func portales(_ m: WKScriptMessage) {
        guard esMisPortales(m), let servidor = servidorDeFormularios, let cuerpo = m.body as? [String: Any],
              let accion = cuerpo["accion"] as? String else { return }
        // Every answer goes to the Mis datos document that asked, and is dropped if the window has gone elsewhere since.
        let marco = m.frameInfo, origen = web.url
        let documento = (cuerpo["doc"] as? String) ?? ""  // the page's own token of this document: a reload has another
        func decirA(_ funcion: String, _ texto: String) { decirEnPortales(funcion, texto, marco, origen, documento) }
        func decir(_ texto: String) { decirA("listo", texto) }
        if accion == "lista" {
            servidor.pedir("/llenar/ventana/portal", ["accion": "lista"]) { estado, json in
                guard estado == 200, let datos = try? JSONSerialization.data(withJSONObject: json), let texto = String(data: datos, encoding: .utf8) else {
                    decirA("dice", "Hunter no pudo leer tu lista de portales.")
                    return
                }
                decirA("lista", texto)
            }
            return
        }
        guard let host = (cuerpo["host"] as? String).flatMap({ Portales.hostValido($0) }) else { decir("Revisa la dirección del portal."); return }
        if accion == "reanudar" {
            servidor.pedir("/llenar/ventana/portal", ["accion": "reanudada", "host": host]) { estado, _ in
                decir(estado == 200 ? "Hunter podrá entrar ahí la próxima vez que abras el formulario." : "Hunter no pudo reanudar ese portal.")
            }
            return
        }
        guard accion == "guardar" || accion == "olvidar" else { return }
        guard Portales.ocupar(host) else { decir("Hunter está terminando otro cambio de ese portal: espera un momento."); return }
        func fin(_ texto: String) { Portales.soltar(host); decir(texto) }
        // The email a change takes over is the one of the saved entry, never what the page says it was.
        servidor.pedir("/llenar/ventana/portal", ["accion": "preparar", "host": host]) { estado, json in
            guard estado == 200 else { fin("Hunter no puede guardar la contraseña de ese portal."); return }
            let versionAntes = (json["v"] as? String) ?? ""
            let anterior = (json["anterior"] as? String).flatMap { Portales.cuentaValida($0) }
            if accion == "olvidar" {
                guard anterior != nil else { fin("Ese portal no está en tu lista."); return }
                Portales.cola.async {
                    let borrada = Portales.borrarTodos(host: host)  // every item of the host, so none is left without an entry
                    DispatchQueue.main.async {
                        guard borrada else { fin("No pude confirmar que se borrara del Llavero: el portal sigue en la lista."); return }
                        servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": host]) { estado, _ in
                            fin(estado == 200 ? "Olvidé ese portal y borré su contraseña del Llavero."
                                              : "Borré la contraseña del Llavero, pero Hunter no quitó el portal de la lista: pulsa Olvidar otra vez.")
                        }
                    }
                }
                return
            }
            guard let cuenta = (cuerpo["cuenta"] as? String).flatMap({ Portales.cuentaValida($0) }), let valor = cuerpo["valor"] as? String,
                  !valor.isEmpty else { fin("Revisa el portal, tu correo y la contraseña."); return }
            let guardarYAnotar = { (autorizado: Bool) in
                Portales.cola.async {
                    let guardado = Portales.guardar(host: host, cuenta: cuenta, clave: valor, anterior: anterior, autorizado: autorizado)
                    let cambio = guardado.cambio, incierta = guardado.incierta
                    DispatchQueue.main.async {
                        guard let cambio = cambio else {
                            fin(incierta ? "No pude guardarla y no pude comprobar la contraseña anterior: pulsa Reemplazar y guárdala otra vez."
                                         : "No pude guardarla en el Llavero (¿está bloqueado?). Tu contraseña anterior sigue como estaba.")
                            return
                        }
                        // What the Keychain holds is settled by what Hunter's list says now (its version changed only if it noted this pair).
                        let rematar = { (anotada: Bool) in
                            Portales.cola.async {
                                if anotada {
                                    let retirada = Portales.confirmar(cambio)
                                    DispatchQueue.main.async {
                                        fin(retirada ? "Guardada en el Llavero de esta Mac."
                                                     : "Guardé la nueva, pero no pude retirar la del correo anterior: pulsa Olvidar en ese portal (borra las dos) y guárdala otra vez.")
                                    }
                                } else {
                                    let vuelto = Portales.deshacer(cambio)
                                    DispatchQueue.main.async {
                                        fin(vuelto ? "Hunter no pudo anotar el portal: dejé todo como estaba."
                                                   : "Hunter no pudo anotar el portal y el Llavero no volvió a su estado: guárdala otra vez.")
                                    }
                                }
                            }
                        }
                        servidor.pedir("/llenar/ventana/portal", ["accion": "guardada", "host": host, "cuenta": cuenta]) { estado, _ in
                            if estado == 200 { rematar(true); return }
                            // A lost answer proves nothing: ask what the list holds, and touch nothing while that is uncertain.
                            servidor.pedir("/llenar/ventana/portal", ["accion": "preparar", "host": host]) { otro, ahora in
                                guard otro == 200 else {
                                    fin("No pude comprobar si Hunter anotó el portal y dejé el Llavero como está: revisa Mis portales y, si hace falta, pulsa Olvidar.")
                                    return
                                }
                                rematar((ahora["v"] as? String) != versionAntes && (ahora["anterior"] as? String) == cuenta)
                            }
                        }
                    }
                }
            }
            if anterior != nil {
                // Replacing reads the item that is there, so Touch ID comes first.
                Portales.autenticar("Hunter va a reemplazar la contraseña que guardaste de \(host).") { ok in
                    if ok { guardarYAnotar(true) } else { fin("Cancelaste el permiso de tu Mac: no cambié nada.") }
                }
            } else {
                guardarYAnotar(false)
            }
        }
    }

    /// One call of the page's `HunterPortales` object with one string argument, to the frame that asked and only while the
    /// window still shows the page it asked from.
    private func decirEnPortales(_ funcion: String, _ texto: String, _ marco: WKFrameInfo, _ origen: URL?, _ documento: String) {
        guard funcion == "listo" || funcion == "lista" || funcion == "dice", web.url == origen, origen != nil, !documento.isEmpty else { return }
        // The text goes to the page only after the document in the frame says it is the one that asked (its own token): a reload of
        // the same address, which has another, never receives data meant for the old document.
        web.callAsyncJavaScript("return window.HunterPortales ? window.HunterPortales.doc : null;", arguments: [:], in: marco, in: .page) { [weak self] r in
            guard let self = self, case .success(let visto) = r, (visto as? String) == documento, self.web.url == origen else { return }
            self.web.callAsyncJavaScript("if (window.HunterPortales && window.HunterPortales.doc === documento && window.HunterPortales[nombre]) window.HunterPortales[nombre](texto, documento);",
                                         arguments: ["nombre": funcion, "texto": texto, "documento": documento], in: marco, in: .page) { _ in }
        }
    }
}
