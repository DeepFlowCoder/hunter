import UIKit
import WebKit

/// The one live web view, so the app's lifecycle can reach the page it shows.
@MainActor
final class WebBridge {
    weak var webView: WKWebView?
    /// Answers the page's waiting alert or confirm as cancelled; WebKit needs every dialog's handler called.
    var cancelDialog: (() -> Void)?
    /// The temporary folder of a downloaded file while its share sheet is open.
    var sharedFolder: URL?
    /// The share sheet or alert on screen. Leaving the app dismisses this controller itself: dismissing through the
    /// key window's root controller depends on the scene still having a key window as it goes to the background.
    weak var presented: UIViewController?

    /// Sheets and dialogs are presented above the app's own views, so neither the privacy cover nor the lock screen
    /// hides them. Leaving the app closes them: a file shared or a dialog answered after Face ID must be asked again.
    func closePresented() {
        cancelDialog?()
        cancelDialog = nil
        if let folder = sharedFolder { try? FileManager.default.removeItem(at: folder) }
        sharedFolder = nil
        presented?.dismiss(animated: false)
        presented = nil
    }

    /// Hunter's deck holds decisions for eight seconds before sending them. Leaving the app calls the page's own
    /// `hunterBeforeQuit`, which sends the waiting ones now and takes no more; the caller reloads the page on return.
    func beforeQuit() async {
        guard let webView else { return }
        let task = UIApplication.shared.beginBackgroundTask(withName: "hunterBeforeQuit")
        defer { UIApplication.shared.endBackgroundTask(task) }
        // The page may never answer; five seconds is all the app waits.
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            var finished = false
            func finish() {
                guard !finished else { return }
                finished = true
                continuation.resume()
            }
            Task { @MainActor in
                _ = try? await webView.callAsyncJavaScript(
                    "if (window.hunterBeforeQuit) { await window.hunterBeforeQuit(); } return true;",
                    arguments: [:], in: nil, contentWorld: .page)
                finish()
            }
            Task { @MainActor in
                try? await Task.sleep(for: .seconds(5))
                finish()
            }
        }
    }

    func load(_ url: URL) {
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "GET"
        webView?.load(request)
    }

    func reload() {
        guard let webView else { return }
        if webView.url != nil { webView.reload() }
    }
}
