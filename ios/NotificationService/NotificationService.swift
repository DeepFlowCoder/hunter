import HunterCore
import UserNotifications

/// Runs on the phone when Hunter's push arrives (mutable-content): asks the Mac for today's sentence, signed with the
/// extensions key once the Mac proved it holds it, and replaces the placeholder body with the sentence's lock-screen
/// text (Notice.lockScreenText). Any failure leaves the body the push carried.
final class NotificationService: UNNotificationServiceExtension {
    private let lock = NSLock()
    private var handler: ((UNNotificationContent) -> Void)?
    private var content: UNMutableNotificationContent?
    private var task: Task<Void, Never>?

    override func didReceive(_ request: UNNotificationRequest,
                             withContentHandler contentHandler: @escaping (UNNotificationContent) -> Void) {
        handler = contentHandler
        let mutable = request.content.mutableCopy() as? UNMutableNotificationContent
        content = mutable
        guard let mutable, let endpoint = SharedStore.endpoint, let key = Self.key() else { return finish(request.content) }
        let link = MacLink(endpoint: endpoint, key: key, purpose: .extensions)
        task = Task {
            if case .answered(let status, let data) = await link.send(Notice.sentenceRequest(endpoint: endpoint)) {
                mutable.body = Notice.body(current: mutable.body, status: status, data: data)
            }
            self.finish(mutable)
        }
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

    private static func key() -> DeviceKey? {
        var key = SharedStore.loadExtensionsKey()
        #if DEBUG
        // The ad hoc signed simulator build of the CI journey may carry no Keychain group: the app leaves a copy here.
        key = key ?? SharedStore.testExtensionsKey
        #endif
        return key
    }

    #if DEBUG
    /// The CI journey reads this file to see what the extension delivered; a release build never writes it.
    private static func keepForTests(_ body: String) {
        guard let folder = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: SharedStore.appGroup) else { return }
        try? body.write(to: folder.appendingPathComponent("last-notice.txt"), atomically: true, encoding: .utf8)
    }
    #endif
}
