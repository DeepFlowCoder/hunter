import HunterCore
import SwiftUI
import WebKit

/// Hunter's phone pages, served by the Mac over https on the paired tailnet host. The store is non-persistent: the
/// session the Mac opened for this phone is put in it each time the view is made, and nothing the pages keep
/// outlives it.
struct HunterWebView: UIViewRepresentable {
    let model: AppModel
    let endpoint: Endpoint
    let session: MacSession
    /// The page the view opens first: the tab asked for, or the test build's start address.
    let initialPath: String

    func makeCoordinator() -> Coordinator { Coordinator(model: model, endpoint: endpoint, session: session) }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        // The app has its own tab bar: the page's phone tabs (.mobile-tabs, tooling/ui_base.py) would be a second one.
        let hideTabs = "var s=document.createElement('style');s.textContent='.mobile-tabs{display:none!important}body{padding-bottom:0!important}';document.documentElement.appendChild(s);"
        configuration.userContentController.addUserScript(
            WKUserScript(source: hideTabs, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        // The page's notice buttons reach the app through this one handler: the permission prompt and the push
        // address belong to the app. It answers only Hunter's own page in the main frame.
        context.coordinator.notices = NoticeHandler.Bridge(handler: model.notices, endpoint: endpoint)
        configuration.userContentController.addScriptMessageHandler(
            context.coordinator.notices!, contentWorld: .page, name: "hunterAviso")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = context.coordinator
        view.uiDelegate = context.coordinator
        view.allowsBackForwardNavigationGestures = true
        view.accessibilityIdentifier = "hunter-web"
        model.bridge.webView = view
        let home = endpoint.page(initialPath) ?? endpoint.home
        let load = {
            var request = URLRequest(url: home, timeoutInterval: 15)
            request.httpMethod = "GET"
            view.load(request)
        }
        if let cookie = endpoint.sessionCookie(session) {
            configuration.websiteDataStore.httpCookieStore.setCookie(cookie, completionHandler: load)
        } else {
            load()
        }
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}

    @MainActor
    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
        let model: AppModel
        let endpoint: Endpoint
        /// The session whose cookie the view's store holds now.
        private var session: MacSession
        var notices: NoticeHandler.Bridge?

        init(model: AppModel, endpoint: Endpoint, session: MacSession) {
            self.model = model
            self.endpoint = endpoint
            self.session = session
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else { return decisionHandler(.cancel) }
            switch LinkPolicy.destination(for: url, home: endpoint.home) {
            case .inside:
                if action.targetFrame == nil { webView.load(action.request); return decisionHandler(.cancel) }
                decisionHandler(.allow)
            case .safari:
                // Subframes of an allowed page (embeds) are not links the person tapped.
                if action.targetFrame?.isMainFrame == false { return decisionHandler(.cancel) }
                UIApplication.shared.open(url)
                decisionHandler(.cancel)
            case .ignore:
                decisionHandler(.cancel)
            }
        }

        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
            if response.isForMainFrame, let http = response.response as? HTTPURLResponse {
                if MacOutage.isOutage(status: http.statusCode) {
                    model.phase = .outage
                    return decisionHandler(.cancel)
                }
                // The Mac has no session for this page (Hunter restarted, or the deck opened a newer one): the app
                // opens one and shows the page again; nothing the page sent was done without a session.
                if http.value(forHTTPHeaderField: "X-Hunter-Session") == "none" {
                    decisionHandler(.cancel)
                    return renew(webView, page: webView.url ?? http.url)
                }
            }
            let disposition = (response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")
            if response.isForMainFrame && (LinkPolicy.isAttachment(contentDisposition: disposition) || !response.canShowMIMEType) {
                return decisionHandler(.download)
            }
            decisionHandler(.allow)
        }

        private func renew(_ webView: WKWebView, page: URL?) {
            let stale = session
            Task { @MainActor in
                // A failure has already put the app on the screen that says why.
                guard let fresh = await model.renewSession(replacing: stale), let cookie = endpoint.sessionCookie(fresh) else { return }
                session = fresh
                await webView.configuration.websiteDataStore.httpCookieStore.setCookie(cookie)
                var request = URLRequest(url: page ?? endpoint.home, timeoutInterval: 15)
                request.httpMethod = "GET"
                webView.load(request)
            }
        }

        // MARK: attachments: saved to a temporary file, then handed to the share sheet (save, AirDrop, print)

        func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
            download.delegate = self
        }

        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
            download.delegate = self
        }

        private var downloaded: [ObjectIdentifier: URL] = [:]

        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                      suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let file = folder.appendingPathComponent(LinkPolicy.downloadName(suggestedFilename))
            downloaded[ObjectIdentifier(download)] = file
            completionHandler(file)
        }

        func downloadDidFinish(_ download: WKDownload) {
            guard let file = downloaded.removeValue(forKey: ObjectIdentifier(download)) else { return }
            let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
            model.bridge.sharedFolder = file.deletingLastPathComponent()
            sheet.completionWithItemsHandler = { [bridge = model.bridge] _, _, _, _ in
                try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
                bridge.sharedFolder = nil
            }
            let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
            scene?.keyWindow?.rootViewController?.present(sheet, animated: true)
            model.bridge.presented = sheet
        }

        func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
            if let file = downloaded.removeValue(forKey: ObjectIdentifier(download)) {
                try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
            }
            if MacOutage.isOutage(error) { model.phase = .outage }
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            if MacOutage.failsTheLoad(error) { model.phase = .outage }
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if MacOutage.isOutage(error) { model.phase = .outage }
        }

        // Hunter's pages ask with confirm() before destructive steps; without these WebKit answers "no" silently.
        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            present(message, actions: [(Copy.ok, .default, { completionHandler() })], onClose: completionHandler)
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            present(message, actions: [(Copy.cancel, .cancel, { completionHandler(false) }),
                                       (Copy.ok, .default, { completionHandler(true) })],
                    onClose: { completionHandler(false) })
        }

        private func present(_ message: String, actions: [(String, UIAlertAction.Style, () -> Void)],
                             onClose: @escaping () -> Void) {
            let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
            model.bridge.cancelDialog = onClose
            for (title, style, handler) in actions {
                alert.addAction(UIAlertAction(title: title, style: style) { [bridge = model.bridge] _ in
                    bridge.cancelDialog = nil
                    handler()
                })
            }
            let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
            scene?.keyWindow?.rootViewController?.present(alert, animated: true)
            model.bridge.presented = alert
        }
    }
}
