import AppKit
import AuthenticationServices

/// «Conectar Gmail» in Hunter's window. Handed to the browser, Google's sign-in left a tab open at its end that no page
/// can close, since no script of that page opened it. The window runs it instead in macOS's own sign-in window for apps
/// (ASWebAuthenticationSession), which shares the Google sign-in of the person's browser. Google still answers at
/// Hunter's server (127.0.0.1, the only address a Desktop-app credential allows); the server finishes the connection and
/// then sends the sign-in window to an address of `esquema` (sources_ui.WINDOW_RETURN), where it closes itself. The
/// page that asked reloads itself with the result (sources_ui.GMAIL_RETURN_SCRIPT): nothing comes back through here.
final class AccesoDeGoogle: NSObject, ASWebAuthenticationPresentationContextProviding {
    static let esquema = "hunter-gmail"
    private var sesion: ASWebAuthenticationSession?
    /// Which press the open sign-in window belongs to: a late answer of one that was replaced changes nothing.
    private var vez = 0
    private weak var ventana: NSWindow?

    /// A second press starts over, closing the sign-in window still open. `fallo` is told why the sign-in window could
    /// not open; the person closing it is not a failure.
    func empezar(_ url: URL, sobre ventana: NSWindow, fallo: @escaping (String) -> Void) {
        sesion?.cancel()
        vez += 1
        let esta = vez
        self.ventana = ventana
        let s = ASWebAuthenticationSession(url: url, callbackURLScheme: AccesoDeGoogle.esquema) { [weak self] _, error in
            DispatchQueue.main.async {
                guard let self, self.vez == esta else { return }
                self.sesion = nil
                if let error, (error as? ASWebAuthenticationSessionError)?.code != .canceledLogin {
                    fallo(error.localizedDescription)
                }
            }
        }
        s.presentationContextProvider = self
        sesion = s
        if !s.start() {
            sesion = nil
            fallo("macOS no abrió su ventana de inicio de sesión")
        }
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        ventana ?? NSApp.mainWindow ?? ASPresentationAnchor()
    }
}
