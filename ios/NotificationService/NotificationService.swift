import HunterCore
import UserNotifications

/// Runs on the phone when Hunter's push arrives (mutable-content): asks the Mac for today's sentence with the
/// extensions credential and replaces the placeholder body. Any failure leaves the body the push carried.
final class NotificationService: UNNotificationServiceExtension {
    private let lock = NSLock()
    private var handler: ((UNNotificationContent) -> Void)?
    private var content: UNMutableNotificationContent?
    private var task: URLSessionDataTask?

    override func didReceive(_ request: UNNotificationRequest,
                             withContentHandler contentHandler: @escaping (UNNotificationContent) -> Void) {
        handler = contentHandler
        let mutable = request.content.mutableCopy() as? UNMutableNotificationContent
        content = mutable
        guard let mutable, let fetch = Self.sentenceRequest() else { return finish(request.content) }
        task = URLSession(configuration: .ephemeral).dataTask(with: fetch) { data, response, _ in
            let status = (response as? HTTPURLResponse)?.statusCode
            mutable.body = Notice.body(current: mutable.body, status: status, data: data)
            self.finish(mutable)
        }
        task?.resume()
    }

    override func serviceExtensionTimeWillExpire() {
        task?.cancel()
        if let content { finish(content) }
    }

    /// The system takes the handler once: a cancelled fetch and the expiry may both get here.
    private func finish(_ result: UNNotificationContent) {
        lock.lock()
        let done = handler
        handler = nil
        lock.unlock()
        #if DEBUG
        Self.keepForTests(result.body)
        #endif
        done?(result)
    }

    private static func sentenceRequest() -> URLRequest? {
        guard let defaults = UserDefaults(suiteName: Notice.Shared.group),
              let endpoint = Notice.Shared.endpoint(defaults) else { return nil }
        var credential = SharedStore.loadExtensionsCredential()
        #if DEBUG
        // The ad hoc signed simulator build of the CI journey may carry no Keychain group: the app leaves a copy here.
        credential = credential ?? SharedStore.testExtensionsCredential
        #endif
        guard let credential else { return nil }
        return Notice.sentenceRequest(endpoint: endpoint, credential: credential)
    }

    #if DEBUG
    /// The CI journey reads this file to see what the extension delivered; a release build never writes it.
    private static func keepForTests(_ body: String) {
        guard let folder = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: Notice.Shared.group) else { return }
        try? body.write(to: folder.appendingPathComponent("last-notice.txt"), atomically: true, encoding: .utf8)
    }
    #endif
}
