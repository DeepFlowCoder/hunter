// «Mis portales» in Hunter's own window (tooling/portales_ui.py): the page's form hands the password to this handler, which is
// the only place it is written or deleted. The page never gets it back, Hunter's server is told the host and the email only
// (`/llenar/ventana/portal`), and the page is told one fixed sentence. The form window reads it later (FormularioEntrar.swift).
import AppKit
import WebKit

extension Ventana {
    /// Only the main frame of a Hunter page of this window may ask, as for `llenar`.
    func portales(_ m: WKScriptMessage) {
        guard mostrando == nil, m.frameInfo.isMainFrame, m.webView === web, let base = inicio,
              let pagina = m.frameInfo.request.url, Destino.para(pagina, inicio: base) == .dentro,
              let cuerpo = m.body as? [String: Any], let accion = cuerpo["accion"] as? String,
              let servidor = servidorDeFormularios,
              let host = (cuerpo["host"] as? String).flatMap({ Portales.hostValido($0) }) else { return }
        switch accion {
        case "guardar":
            guard let cuenta = (cuerpo["cuenta"] as? String).flatMap({ Portales.cuentaValida($0) }), let valor = cuerpo["valor"] as? String,
                  !valor.isEmpty else { decirEnPortales("Revisa el portal, tu correo y la contraseña."); return }
            DispatchQueue.global().async {
                let guardada = Portales.guardar(host: host, cuenta: cuenta, clave: valor)
                DispatchQueue.main.async {
                    guard guardada else { self.decirEnPortales("No pude guardarla en el Llavero. No cambié nada."); return }
                    servidor.pedir("/llenar/ventana/portal", ["accion": "guardada", "host": host, "cuenta": cuenta]) { estado, _ in
                        self.decirEnPortales(estado == 200 ? "Guardada en el Llavero de esta Mac." : "La guardé en el Llavero, pero Hunter no la anotó: guárdala otra vez.")
                    }
                }
            }
        case "olvidar":
            servidor.pedir("/llenar/ventana/portal", ["accion": "olvidada", "host": host]) { estado, _ in
                self.decirEnPortales(estado == 200 ? "Olvidé ese portal." : "Hunter no pudo olvidar ese portal.")
            }
        default:
            break
        }
    }

    /// One fixed sentence back to the page; it never carries a value.
    private func decirEnPortales(_ texto: String) {
        let seguro = texto.replacingOccurrences(of: "\\", with: "").replacingOccurrences(of: "'", with: "")
        web.evaluateJavaScript("window.HunterPortales && window.HunterPortales.listo('\(seguro)')") { _, _ in }
    }
}
