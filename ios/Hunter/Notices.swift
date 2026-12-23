import HunterCore
import UIKit
import UserNotifications
import WebKit

/// Receives the push address Apple gives the app after `registerForRemoteNotifications`.
final class PushDelegate: NSObject, UIApplicationDelegate {
    static let tokenArrived = Notification.Name("HunterPushToken")

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        NotificationCenter.default.post(name: Self.tokenArrived, object: nil, userInfo: ["token": Notice.hex(deviceToken)])
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        NotificationCenter.default.post(name: Self.tokenArrived, object: nil, userInfo: [:])
    }
}

/// «Avisarme en este iPhone», «Probar aviso» and «Dejar de avisarme»: the app asks for notification permission only
/// when the person presses the first one, then hands Apple's address to the Mac with the extensions credential.
@MainActor
final class NoticeHandler {
    private let vault = Vault()

    private func credential() -> String? { vault.loadExtensions() }

    private func send(_ request: URLRequest) async -> (status: Int, error: String?, data: Data?) {
        guard let (data, response) = try? await URLSession(configuration: .ephemeral).data(for: request),
              let http = response as? HTTPURLResponse else { return (0, nil, nil) }
        return (http.statusCode, (try? JSONDecoder().decode(ServerError.self, from: data))?.error, data)
    }

    /// A CI simulator does not always get an address from `registerForRemoteNotifications`. The journey drives the
    /// debug build against a test Mac and only needs the Mac to store some address, so that build, in a simulator,
    /// sends a fixed one; a release build or a real iPhone gets Apple's answer or none.
    private nonisolated static var fallbackToken: String? {
        #if DEBUG && targetEnvironment(simulator)
        return TestMode.on ? String(repeating: "ab", count: 32) : nil
        #else
        return nil
        #endif
    }

    private func token() async -> String? {
        await withCheckedContinuation { continuation in
            var finished = false
            var observer: NSObjectProtocol?
            func finish(_ value: String?) {
                guard !finished else { return }
                finished = true
                if let observer { NotificationCenter.default.removeObserver(observer) }
                continuation.resume(returning: value)
            }
            observer = NotificationCenter.default.addObserver(forName: PushDelegate.tokenArrived, object: nil,
                                                               queue: .main) { note in
                finish(note.userInfo?["token"] as? String ?? Self.fallbackToken)
            }
            UIApplication.shared.registerForRemoteNotifications()
            DispatchQueue.main.asyncAfter(deadline: .now() + 20) { finish(Self.fallbackToken) }
        }
    }

    func activate(endpoint: Endpoint) async -> String {
        guard let credential = credential() else { return Copy.noticesNotPaired }
        let center = UNUserNotificationCenter.current()
        // Only an alert: the notice carries no badge and no sound.
        guard (try? await center.requestAuthorization(options: [.alert])) == true else { return Copy.noticesDenied }
        guard let address = await token() else { return Copy.noticesNoToken }
        let answer = await send(Notice.post(endpoint.noticesOn, credential: credential, json: ["token": address]))
        switch answer.status {
        case 200: return Notice.hasKey(data: answer.data) ? Copy.noticesOn : Copy.noticesNoKey
        case 401: return Copy.noticesNotPaired
        case 0: return Copy.noticesNoMac
        default: return answer.error ?? Copy.noticesNoMac
        }
    }

    func test(endpoint: Endpoint) async -> String {
        guard let credential = credential() else { return Copy.noticesNotPaired }
        let answer = await send(Notice.post(endpoint.noticesTest, credential: credential))
        switch answer.status {
        case 200: return "Listo: el aviso va en camino."
        case 0: return Copy.noticesNoMac
        case 401: return Copy.noticesNotPaired
        default: return answer.error ?? Copy.noticesNoMac
        }
    }

    func deactivate(endpoint: Endpoint) async -> String {
        guard let credential = credential() else { return Copy.noticesNotPaired }
        let answer = await send(Notice.post(endpoint.noticesOff, credential: credential))
        if answer.status == 200 { UIApplication.shared.unregisterForRemoteNotifications() }
        return answer.status == 200 ? Copy.noticesOff : (answer.status == 0 ? Copy.noticesNoMac : Copy.noticesNotPaired)
    }

    /// The page's side of the handler: only Hunter's own page, in its main frame, may ask.
    final class Bridge: NSObject, WKScriptMessageHandlerWithReply {
        let handler: NoticeHandler
        let endpoint: Endpoint

        init(handler: NoticeHandler, endpoint: Endpoint) {
            self.handler = handler
            self.endpoint = endpoint
        }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                                   replyHandler: @escaping (Any?, String?) -> Void) {
            guard message.frameInfo.isMainFrame, message.frameInfo.securityOrigin.host == endpoint.host,
                  let action = (message.body as? [String: Any])?["accion"] as? String else {
                return replyHandler(nil, "not allowed")
            }
            let handler = handler, endpoint = endpoint
            Task { @MainActor in
                let text: String
                switch action {
                case "activar": text = await handler.activate(endpoint: endpoint)
                case "probar": text = await handler.test(endpoint: endpoint)
                case "quitar": text = await handler.deactivate(endpoint: endpoint)
                default: return replyHandler(nil, "unknown action")
                }
                replyHandler(["mensaje": text], nil)
            }
        }
    }
}
