import UIKit
import WebKit

/// The one live web view, so the app's lifecycle can reach the page it shows.
@MainActor
final class WebBridge {
    weak var webView: WKWebView?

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

    func reload() {
        guard let webView else { return }
        if webView.url != nil { webView.reload() }
    }
}
