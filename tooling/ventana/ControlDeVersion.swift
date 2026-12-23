// The title bar's «Buscar versión nueva» control, right after the title: one button that runs the menu's own
// command (`Ventana.buscarVersion`) and says what `AvisoDeVersion` knows. It only exists where the bundle carries
// Sparkle, so the project install, the phone and the browser never see it.
import AppKit

/// Asks the window again whether it may be pressed each time the toolbar validates, like a menu item.
final class ItemDeVersion: NSToolbarItem {
    var comprobar: (() -> Void)?
    override func validate() { comprobar?() }
}

final class BotonDeVersion: NSButton {
    /// Filled green: the update is already downloaded and waits for the quit.
    var lleno = false { didSet { pintar() } }
    var suave = false { didSet { pintar() } }

    /// Hunter's own --apply and --on-apply (Estados.swift), the pair the app's filled buttons use: AA text on the fill.
    static let relleno = NSColor(name: nil) { a in
        a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0x8f / 255, green: 0xd0 / 255, blue: 0xa8 / 255, alpha: 1)
            : NSColor(srgbRed: 0x2f / 255, green: 0x6b / 255, blue: 0x4f / 255, alpha: 1)
    }
    static let sobreRelleno = NSColor(name: nil) { a in
        a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0x10 / 255, green: 0x13 / 255, blue: 0x0f / 255, alpha: 1) : .white
    }

    /// Hunter's --consider-ink: the tone of a check that failed, so it never reads as the idle state.
    static let aviso = NSColor(name: nil) { a in
        a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0xf4 / 255, green: 0xb2 / 255, blue: 0x72 / 255, alpha: 1)
            : NSColor(srgbRed: 0x8c / 255, green: 0x4b / 255, blue: 0x0c / 255, alpha: 1)
    }

    lazy var anchoFijo: NSLayoutConstraint = widthAnchor.constraint(equalToConstant: 100)
    lazy var altoFijo: NSLayoutConstraint = heightAnchor.constraint(equalToConstant: 24)

    override init(frame: NSRect) {
        super.init(frame: frame)
        translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([anchoFijo, altoFijo])
    }

    required init?(coder: NSCoder) { fatalError("no se arma desde un archivo") }

    override func viewDidChangeEffectiveAppearance() { pintar() }

    func pintar() {
        wantsLayer = true
        effectiveAppearance.performAsCurrentDrawingAppearance {
            layer?.cornerRadius = 12
            layer?.backgroundColor = (lleno ? BotonDeVersion.relleno : suave ? BotonDeVersion.relleno.withAlphaComponent(0.18) : .clear).cgColor
        }
    }
}

extension Ventana {
    static let identificadorDeVersion = "actualizar"
    static let identificadorDeTitulo = "titulo"

    /// Puts the control after the arrows and the title, then a flexible space so the rest of the bar stays empty.
    /// `instalada` is the running version as a person reads it (`1.4`, `1.4-prueba.1`); `canal` the Ajustes choice.
    func instalarControlDeVersion(instalada: String, canal: @escaping () -> String) {
        instaladaMostrada = instalada
        let a = AvisoDeVersion(ajustes: ajustes, instalada: instalada.replacingOccurrences(of: "-", with: "."), canalElegido: canal)
        a.alCambiar = { [weak self] in self?.pintarControlDeVersion() }
        aviso = a
        leerCanal = canal
        let boton = BotonDeVersion()
        boton.isBordered = false
        boton.imageHugsTitle = true
        boton.target = self
        boton.action = #selector(buscarVersion)
        let item = ItemDeVersion(itemIdentifier: NSToolbarItem.Identifier(Ventana.identificadorDeVersion))
        item.view = boton
        item.visibilityPriority = .high
        item.autovalidates = true
        item.comprobar = { [weak self] in self?.pintarControlDeVersion() }
        itemDeVersion = item
        botonDeVersion = boton
        // AppKit puts a toolbar's own items at the trailing edge, away from the title. The title is drawn by the bar
        // itself instead, so the control follows it at the leading edge; the window keeps its title for the system.
        let rotulo = NSToolbarItem(itemIdentifier: NSToolbarItem.Identifier(Ventana.identificadorDeTitulo))
        let texto = NSTextField(labelWithString: window.title)
        texto.font = NSFont.titleBarFont(ofSize: 0)
        texto.textColor = .secondaryLabelColor
        rotulo.view = texto
        itemDeTitulo = rotulo
        window.titleVisibility = .hidden
        window.toolbar?.insertItem(withItemIdentifier: rotulo.itemIdentifier, at: 2)
        window.toolbar?.insertItem(withItemIdentifier: item.itemIdentifier, at: 3)
        window.toolbar?.insertItem(withItemIdentifier: .flexibleSpace, at: 4)
        pintarControlDeVersion()
    }

    /// The Ajustes channel changed while an offer was remembered: it belonged to the other channel.
    func revisarCanalDeVersion() {
        guard let a = aviso, let leer = leerCanal else { return }
        DispatchQueue.global().async {
            let elegido = leer()
            DispatchQueue.main.async { a.canalCambio(a: elegido) }
        }
    }

    func pintarControlDeVersion() {
        guard let boton = botonDeVersion, let item = itemDeVersion, let a = aviso else { return }
        let enPagina = inicio != nil && mostrando == nil  // the same test as the menu command's
        let texto: String, ayuda: String, voz: String
        var simbolo: String?
        var etiqueta = ""
        boton.lleno = false
        boton.suave = false
        var activo = enPagina
        let canal: (OfertaDeVersion) -> String = { $0.esDePrueba ? "canal Prueba" : "canal Estable" }
        switch a.estado {
        case .quieto:
            texto = "Buscar versión nueva"
            ayuda = "Buscar versión nueva. Tienes la \(instaladaMostrada)."
            voz = "Buscar versión nueva. Versión instalada \(instaladaMostrada)"
        case .buscando:
            texto = "Buscando…"
            ayuda = "Buscando una versión nueva."
            voz = "Buscando una versión nueva. Versión instalada \(instaladaMostrada)"
            activo = false
        case .oferta(let o):
            texto = "Actualizar a \(o.mostrada)"
            etiqueta = o.esDePrueba ? "Prueba" : ""
            simbolo = "arrow.down.circle"
            boton.suave = true
            ayuda = "Hay una versión nueva, \(o.mostrada) (\(canal(o))). Tienes la \(instaladaMostrada). Presiona para verla."
            voz = "Actualizar de \(instaladaMostrada) a \(o.mostrada), \(canal(o))"
        case .lista(let o):
            texto = "\(o.mostrada) lista para instalar"
            simbolo = "arrow.down.circle.fill"
            boton.lleno = true
            ayuda = "La versión \(o.mostrada) (\(canal(o))) ya está descargada y se instala al salir de Hunter (⌘Q). Hunter se apaga antes."
            voz = "\(o.mostrada) lista para instalar, \(canal(o)). Se instala al salir de Hunter y Hunter se apaga antes"
        case .fallo:
            texto = "Volver a buscar"
            ayuda = "No pude buscar una versión nueva. Presiona para volver a intentarlo."
            voz = "Volver a buscar versión nueva. La última búsqueda falló"
        }
        // Changing the item makes the toolbar validate it again, which lands here: only a real change is drawn.
        let firma = [texto, etiqueta, ayuda, voz, simbolo ?? "", activo ? "1" : "0", boton.lleno ? "1" : "0", boton.suave ? "1" : "0"].joined(separator: "|")
        guard firma != firmaDeVersion else { return }
        firmaDeVersion = firma
        let fuente = NSFont.systemFont(ofSize: 12, weight: .medium)
        let color: NSColor = boton.lleno ? BotonDeVersion.sobreRelleno : boton.suave ? .labelColor : a.estado == .fallo ? BotonDeVersion.aviso : .secondaryLabelColor
        let titulo = NSMutableAttributedString(string: texto, attributes: [.font: fuente, .foregroundColor: color])
        // Opaque, like the label: at 80 % the tag over the soft green fill read below AA in light mode.
        if !etiqueta.isEmpty {
            titulo.append(NSAttributedString(string: "  " + etiqueta.uppercased(), attributes: [
                .font: NSFont.systemFont(ofSize: 9, weight: .bold), .foregroundColor: color, .kern: 0.6]))
        }
        boton.attributedTitle = titulo
        boton.image = simbolo.flatMap {
            NSImage(systemSymbolName: $0, accessibilityDescription: nil)?.withSymbolConfiguration(.init(pointSize: 14, weight: .regular))
        }
        boton.imagePosition = simbolo == nil ? .noImage : .imageLeading
        boton.contentTintColor = boton.lleno ? BotonDeVersion.sobreRelleno : BotonDeVersion.relleno
        boton.toolTip = ayuda
        boton.setAccessibilityLabel(voz)
        boton.isEnabled = activo
        item.label = texto
        item.toolTip = ayuda
        item.isEnabled = activo
        boton.pintar()
        // A toolbar sizes a custom view only from its constraints, never from its intrinsic size.
        let ancho = ceil(titulo.size().width) + (simbolo == nil ? 0 : 22) + 20
        boton.anchoFijo.constant = ancho
        boton.altoFijo.constant = 24
    }
}
