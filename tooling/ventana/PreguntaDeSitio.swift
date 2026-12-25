import AppKit

/// The question a page outside the known systems and off the site of the role's posting raises before Hunter fills it:
/// a native dialog, which the page can neither press nor see. «No llenar» comes first and takes Return, so a stray key,
/// or a page that reloads to ask again while the pass lasts, never sends the person's data; only a click on «Llenar
/// aquí» fills. Kept apart from Formulario.swift so tests/test_formulario_ventana.py compiles it alone.
enum PreguntaDeSitio {
    static func alerta(sitio: String, texto: String) -> NSAlert {
        let a = NSAlert()
        a.messageText = "¿Llenar tus datos en \(sitio)?"
        a.informativeText = texto
        a.addButton(withTitle: "No llenar").keyEquivalent = "\r"
        a.addButton(withTitle: "Llenar aquí").keyEquivalent = ""
        return a
    }

    /// The answer `runModal` gave to `alerta`: only its second button, «Llenar aquí», fills.
    static func llena(_ respuesta: NSApplication.ModalResponse) -> Bool { respuesta == .alertSecondButtonReturn }
}
