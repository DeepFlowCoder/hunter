// `busqueda --aviso "texto"`: posts the daily notice under Hunter's own name and icon (the
// bundle's), and exits. Tapping it opens the app, which goes to Decidir (Ventana.recibirAviso).
// Exit 1 on any failure (no bundle, notifications denied, no answer): tooling/daily_notice.py
// then falls back to the AppleScript notice of before.
import AppKit
import UserNotifications

enum Aviso {
    static let destino = "/decidir"
    static let clave = "ir"

    /// Runs on the main queue inside the app's run loop; ends the process.
    static func enviar(_ texto: String) {
        // UNUserNotificationCenter aborts the process when it has no bundle identity.
        guard Bundle.main.bundleIdentifier != nil else { exit(1) }
        let centro = UNUserNotificationCenter.current()
        // A first-time permission prompt may wait for a person: bound it so the daily run never hangs.
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) { exit(1) }
        centro.requestAuthorization(options: [.alert, .sound]) { permitido, _ in
            guard permitido else { exit(1) }
            let contenido = UNMutableNotificationContent()
            contenido.title = "Hunter"
            contenido.body = texto
            contenido.userInfo = [clave: destino]
            centro.add(UNNotificationRequest(identifier: UUID().uuidString, content: contenido, trigger: nil)) { error in
                exit(error == nil ? 0 : 1)
            }
        }
    }
}
