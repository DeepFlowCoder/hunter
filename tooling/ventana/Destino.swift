import Foundation

/// Where a link goes. Pure on purpose: tests/test_ventana.py compiles this file alone.
enum Destino {
    case dentro      // stays in Hunter's window
    case navegador   // the person's default browser
    case ignorar     // nothing opens it

    /// `inicio` is the one-time entry URL Hunter's own server handed out; only its
    /// scheme, host and port count as "inside". Any other `/entrar` link (the page's
    /// «abrir en mi navegador», for the bookmarklet and Gmail's return) is a session for the
    /// person's browser, not for this window.
    static func para(_ url: URL, inicio: URL) -> Destino {
        switch url.scheme?.lowercased() {
        case "http", "https":
            let mismo = url.host?.lowercased() == inicio.host?.lowercased()
                && (url.port ?? defecto(url)) == (inicio.port ?? defecto(inicio))
                && url.scheme?.lowercased() == inicio.scheme?.lowercased()
            if mismo && url.path == "/entrar" && url.absoluteString != inicio.absoluteString { return .navegador }
            return mismo ? .dentro : .navegador
        case "mailto": return .navegador
        // blob: and about: only exist inside the page that made them.
        case "about", "blob": return .dentro
        // javascript:, file:, custom app schemes: handing them to the system could run something.
        default: return .ignorar
        }
    }

    /// The entry link carries a one-time token and, for this window, the form window's credential (`v=`): neither
    /// goes into a log or an error dialog.
    static func sinEnlaceDeEntrada(_ linea: String) -> String {
        linea.replacingOccurrences(of: #"([?&][tv]=)[A-Za-z0-9_\-]+"#, with: "$1…", options: .regularExpression)
    }

    /// The microphone is for Hunter's own pages only (spoken practice): same scheme, host and port as the entry
    /// link, and audio alone. A page from anywhere else, or a camera request, gets nothing.
    static func permiteMicrofono(esquema: String, host: String, puerto: Int, soloAudio: Bool, inicio: URL) -> Bool {
        guard soloAudio, esquema.lowercased() == "http", inicio.scheme?.lowercased() == "http" else { return false }
        return host.lowercased() == inicio.host?.lowercased() && puerto == (inicio.port ?? 80)
    }

    /// Google's sign-in that Hunter's own server began for «Conectar Gmail»: Google's consent page, whose answer comes
    /// back to this same server. Only that page runs in macOS's sign-in window (AccesoDeGoogle.swift); any other Google
    /// page goes to the browser like every outside link.
    static func esAccesoDeGmail(_ url: URL, inicio: URL) -> Bool {
        guard url.scheme?.lowercased() == "https", url.host?.lowercased() == "accounts.google.com", url.port == nil,
              url.path == "/o/oauth2/v2/auth" else { return false }
        let vuelta = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "redirect_uri" }?.value
        guard let destino = vuelta.flatMap({ URL(string: $0) }), destino.host != nil else { return false }
        return para(destino, inicio: inicio) == .dentro
    }

    private static func defecto(_ url: URL) -> Int { url.scheme?.lowercased() == "https" ? 443 : 80 }

    /// Hunter serves CVs and exports with `Content-Disposition: attachment`; WebKit would
    /// otherwise show a PDF inline and give the person no way to keep the file.
    static func esAdjunto(_ cabecera: String?) -> Bool {
        guard let c = cabecera?.trimmingCharacters(in: .whitespaces).lowercased() else { return false }
        return c.hasPrefix("attachment")
    }
}

/// Where the form window may go. Pure on purpose, like `Destino`.
enum DestinoFormulario {
    /// https only, a real host, no sign-in in the address, and never linkedin.com or a subdomain of it: the window
    /// opens an employer's own page, not LinkedIn. Any other scheme (http, mailto, file, javascript) opens nothing.
    static func permite(_ url: URL) -> Bool {
        guard url.scheme?.lowercased() == "https", url.user == nil, url.password == nil,
              let host = url.host?.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ".")), !host.isEmpty
        else { return false }
        return host != "linkedin.com" && !host.hasSuffix(".linkedin.com")
    }
}
