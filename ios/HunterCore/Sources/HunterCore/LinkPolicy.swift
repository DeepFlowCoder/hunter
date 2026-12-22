import Foundation

/// Where a tapped link goes. A port of tooling/ventana/Destino.swift for the phone: the app shows only Hunter's own
/// pages; every other address leaves for Safari or nowhere.
public enum LinkDestination: Equatable {
    case inside   // stays in the app's web view
    case safari   // the system browser
    case ignore   // nothing opens it
}

public enum LinkPolicy {
    /// `home` is the paired Mac's address; only its scheme, host and port count as inside.
    public static func destination(for url: URL, home: URL) -> LinkDestination {
        switch url.scheme?.lowercased() {
        case "http", "https":
            // LinkedIn never opens in the app, not even if it were the paired address.
            if isLinkedIn(url) { return .safari }
            let same = url.host?.lowercased() == home.host?.lowercased()
                && (url.port ?? defaultPort(url)) == (home.port ?? defaultPort(home))
                && url.scheme?.lowercased() == home.scheme?.lowercased()
            return same ? .inside : .safari
        case "mailto": return .safari
        // blob: and about: only exist inside the page that made them.
        case "about", "blob": return .inside
        // javascript:, file:, custom app schemes: handing them to the system could run something.
        default: return .ignore
        }
    }

    static func isLinkedIn(_ url: URL) -> Bool {
        guard let host = url.host?.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ".")) else { return false }
        return host == "linkedin.com" || host.hasSuffix(".linkedin.com")
    }

    private static func defaultPort(_ url: URL) -> Int { url.scheme?.lowercased() == "https" ? 443 : 80 }

    /// Hunter serves CVs, notes, study PDFs and the data export with `Content-Disposition: attachment`; a web view
    /// would otherwise fill the screen with the file or do nothing. Port of Destino.esAdjunto.
    public static func isAttachment(contentDisposition: String?) -> Bool {
        guard let value = contentDisposition?.trimmingCharacters(in: .whitespaces).lowercased() else { return false }
        return value.hasPrefix("attachment")
    }

    /// A file name safe to write in the temporary folder: the server's suggestion with any path stripped.
    public static func downloadName(_ suggested: String) -> String {
        let name = (suggested as NSString).lastPathComponent.trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        return name.isEmpty ? "Hunter" : name
    }
}
