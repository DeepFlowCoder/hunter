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
        func decir(_ texto: String) { decirEnPortales("listo", texto) }
        if accion == "lista" {
            servidor.pedir("/llenar/ventana/portal", ["accion": "lista"]) { estado, json in
                guard estado == 200, let datos = try? JSONSerialization.data(withJSONObject: json), let texto = String(data: datos, encoding: .utf8) else {
                    self.decirEnPortales("dice", "Hunter no pudo leer tu lista de portales.")
                    return
                }
                self.decirEnPortales("lista", texto)
            }
            return
        }
        guard let host = (cuerpo["host"] as? String).flatMap({ Portales.hostValido($0) }) else { decir("Revisa la dirección del portal."); return }
        switch accion {
        case "guardar":
            guard let cuenta = (cuerpo["cuenta"] as? String).flatMap({ Portales.cuentaValida($0) }), let valor = cuerpo["valor"] as? String,
                  !valor.isEmpty else { decir("Revisa el portal, tu correo y la contraseña."); return }
            let anterior = (cuerpo["anterior"] as? String).flatMap { Portales.cuentaValida($0) }
            Portales.cola.async {
                let cambio = Portales.guardar(host: host, cuenta: cuenta, clave: valor, anterior: anterior)
                DispatchQueue.main.async {
                    guard let cambio = cambio else { decir("No pude guardarla en el Llavero (¿está bloqueado?). Tu contraseña anterior sigue como estaba."); return }
                    servidor.pedir("/llenar/ventana/portal", ["accion": "guardada", "host": host, "cuenta": cuenta]) { estado, _ in
                        if estado == 200 {
                            Portales.cola.async { Portales.confirmar(cambio) }
                            decir("Guardada en el Llavero de esta Mac.")
                        } else {
                            Portales.cola.async {
                                let vuelto = Portales.deshacer(cambio)
                                DispatchQueue.main.async {
                                    decir(vuelto ? "Hunter no pudo anotar el portal: dejé todo como estaba."
                                                 : "Hunter no pudo anotar el portal y el Llavero no volvió a su estado: guárdala otra vez.")
                                }
                            }
                        }
                    }
                }
            }
        case "olvidar":
            guard let cuenta = (cuerpo["cuenta"] as? String).flatMap({ Portales.cuentaValida($0) }) else { decir("Revisa el correo del portal."); return }
            Portales.cola.async {
                let borrada = Portales.borrar(host: host, cuenta: cuenta)
                DispatchQueue.main.async {
                    guard borrada else { decir("No pude borrarla del Llavero: el portal sigue en la lista."); return }
                    servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": host]) { estado, _ in
                        decir(estado == 200 ? "Olvidé ese portal y borré su contraseña del Llavero."
                                            : "Borré la contraseña del Llavero, pero Hunter no quitó el portal de la lista: pulsa Olvidar otra vez.")
                    }
                }
            }
        case "reanudar":
            servidor.pedir("/llenar/ventana/portal", ["accion": "reanudada", "host": host]) { estado, _ in
                decir(estado == 200 ? "Hunter podrá entrar ahí la próxima vez que abras el formulario." : "Hunter no pudo reanudar ese portal.")
            }
        default:
            break
        }
    }

    /// One call of the page's `HunterPortales` object with one string argument, encoded as a JSON string literal.
    private func decirEnPortales(_ funcion: String, _ texto: String) {
        guard funcion == "listo" || funcion == "lista" || funcion == "dice",
              let datos = try? JSONSerialization.data(withJSONObject: texto, options: [.fragmentsAllowed]),
              let literal = String(data: datos, encoding: .utf8) else { return }
        web.evaluateJavaScript("window.HunterPortales && window.HunterPortales.\(funcion)(\(literal))") { _, _ in }
    }
}
