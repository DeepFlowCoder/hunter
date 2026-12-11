// The pages the window draws itself while Hunter's server has no page to show: opening, failure,
// and after Apagar. They are local HTML with no network, in the colors of the app (ui_base.CSS),
// so the first thing on screen is never a blank white view in a dark Mac. Pure on purpose.
import AppKit

enum Estado {
    case abriendo
    case fallo(String)
    case apagado

    var nombre: String {
        switch self {
        case .abriendo: return "abriendo"
        case .fallo: return "fallo"
        case .apagado: return "apagado"
        }
    }
}

enum Pantalla {
    /// The app's own page background (ui_base.CSS `--bg`), light and dark, also behind the window
    /// so nothing flashes before the first page paints.
    static let fondo = NSColor(name: nil) { a in
        a.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0x0f / 255, green: 0x14 / 255, blue: 0x11 / 255, alpha: 1)
            : NSColor(srgbRed: 0xf6 / 255, green: 0xf2 / 255, blue: 0xe9 / 255, alpha: 1)
    }

    static func escapar(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;").replacingOccurrences(of: "\"", with: "&quot;")
    }

    /// A button posts its action name to the window; Ventana only accepts it from these pages.
    private static func boton(_ accion: String, _ texto: String, principal: Bool) -> String {
        "<button class=\(principal ? "p" : "t") onclick=\"webkit.messageHandlers.hunter.postMessage('\(accion)')\">\(texto)</button>"
    }

    static func html(_ estado: Estado) -> String {
        let titulo: String, cuerpo: String
        switch estado {
        case .abriendo:
            titulo = "Abriendo Hunter…"
            cuerpo = "<div class=spin aria-hidden=true></div><h1>Abriendo Hunter…</h1>"
        case .fallo(let motivo):
            titulo = "No se pudo abrir Hunter"
            cuerpo = "<h1>No se pudo abrir Hunter</h1><pre>\(escapar(motivo))</pre>"
                + "<div class=acciones>\(boton("reintentar", "Reintentar", principal: true))"
                + "\(boton("registro", "Ver el registro", principal: false))</div>"
        case .apagado:
            titulo = "Hunter está apagado"
            cuerpo = "<h1>Hunter está apagado</h1><p>La búsqueda, el teléfono y la extensión están detenidos.</p>"
                + "<div class=acciones>\(boton("reintentar", "Encender de nuevo", principal: true))</div>"
        }
        return """
        <!doctype html><html lang=es><meta charset=utf-8><meta name=color-scheme content="light dark">
        <title>\(titulo)</title><style>
        :root{--bg:#f6f2e9;--fg:#1d2621;--muted:#55605a;--card:#fffdf8;--line:#ddd5c4;--field:#78806f;--apply:#2f6b4f;--on-apply:#ffffff;--track:#ebe5d6}
        @media (prefers-color-scheme:dark){:root{--bg:#0f1411;--fg:#e6ede8;--muted:#9aa8a0;--card:#161d19;--line:#26302a;--field:#66756b;--apply:#7fd1a6;--on-apply:#0f1411;--track:#1b241f}}
        *{box-sizing:border-box}html,body{height:100%;margin:0}
        body{background:var(--bg);color:var(--fg);font:16px/1.55 -apple-system,BlinkMacSystemFont,sans-serif;-webkit-font-smoothing:antialiased;
        display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:24px;text-align:center}
        h1{font-size:1.5rem;font-weight:500;letter-spacing:-.02em;margin:0}p{margin:0;color:var(--muted);max-width:32rem}
        pre{font:.9375rem ui-monospace,Menlo,monospace;text-align:left;white-space:pre-wrap;overflow-wrap:anywhere;background:var(--card);
        border:1px solid var(--line);border-radius:10px;padding:12px 14px;max-width:36rem;width:100%;max-height:40vh;overflow:auto;margin:0}
        .acciones{display:flex;gap:10px;flex-wrap:wrap;justify-content:center;margin-top:6px}
        button{min-height:44px;padding:5px 18px;border-radius:8px;border:1px solid var(--field);background:var(--card);color:var(--fg);font:inherit;font-weight:600;cursor:pointer}
        button.p{background:var(--apply);border-color:var(--apply);color:var(--on-apply)}
        button:focus-visible{outline:3px solid var(--apply);outline-offset:2px}
        .spin{width:28px;height:28px;border-radius:50%;border:3px solid var(--track);border-top-color:var(--apply);animation:g 1s linear infinite}
        @keyframes g{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.spin{animation:none}}
        </style><body role=main aria-live=polite>\(cuerpo)</body></html>
        """
    }
}
