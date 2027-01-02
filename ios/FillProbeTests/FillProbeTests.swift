import UIKit
import WebKit
import XCTest

/// The proof that Hunter's form fill works on iOS, inside a WKWebView as the Mac's window runs it, before any iPhone fill is built.
/// Each test loads a synthetic page of tests/fixtures/prellenado/ from the bundle (no network: the page's harness script is inlined and the
/// base address only gives `location` a host), injects form.js the way the Mac window does (form_window.js, form_workday.js, form.js, in one content
/// world of their own, at document end), plus avanzar_ventana.js for Workday, and runs probe.js with a synthetic plan. Nothing here reads the
/// person's data or the Keychain: the values, the plan and the CV (a few bytes of PDF) are invented in this file.
///
/// Each test prints `FILLPROBE <page> filled=N of M cv_attached=yes|no` and, when FILLPROBE_OUT names a file, appends the same line there.
@MainActor
final class FillProbeTests: XCTestCase {
    private static let world = WKContentWorld.world(name: "HunterFillProbe")

    private struct Summary {
        var filled = 0
        var asked = 0
        var uploads: [[String: Any]] = []
        var clicks: [String] = []
        var submitted = 0
        var result: [String: Any] = [:]
    }

    private let cv = Data("%PDF-1.4\n%Synthetic CV, test data only.\n".utf8).base64EncodedString()

    func testGreenhouseFillsTextMenusAndAttachesTheCV() async throws {
        let values: [[String]] = [
            ["^First Name", "Ana"], ["^Last Name", "Ejemplo"], ["Preferred", "Ana"], ["^Email", "ana@example.com"], ["^Phone", "5512345678"],
            ["Location", "Monterrey"], ["LinkedIn", "https://example.com/ana"], ["Website", "https://example.com"],
            ["visa sponsorship", "No"], ["salary", "50000"], ["AI tools", "No"], ["hear about", "LinkedIn"], ["notice period", "2 weeks"],
            ["Work authorization", "Authorized"], ["Gender", "Decline To Self Identify"], ["Hispanic", "Yes"],
            ["Veteran", "I am not a protected veteran"], ["Disability", "No, I do not have a disability"],
        ]
        let s = try await run(page: "greenhouse", host: "job-boards.greenhouse.io", advance: false, spec: ["values": values])
        report("greenhouse", s)
        XCTAssertEqual(s.filled, s.asked, "every field the plan asked for was filled: \(s.result)")
        XCTAssertEqual(s.asked, 19, "text fields, menus and the CV: \(s.result)")
        XCTAssertEqual(s.uploads.count, 1, "the page's own change handler saw one file: \(s.uploads)")
        XCTAssertEqual(s.uploads.first?["name"] as? String, "cv.pdf")
        XCTAssertEqual(s.uploads.first?["head"] as? String, "%PDF-", "the page read the PDF's bytes through the attached File")
        XCTAssertEqual(s.clicks, [], "nothing on the page was pressed, Submit least of all")
        XCTAssertEqual(s.submitted, 0, "the form was never submitted")
    }

    func testWorkdayAdvancesOnlyThroughSaveAndContinueAndNeverSubmits() async throws {
        let step1: [[String]] = [["First Name", "Ana"], ["Last Name", "Ejemplo"], ["Email", "ana@example.com"], ["Phone", "5512345678"],
                                 ["City", "Monterrey"], ["authorized to work", "Yes"]]
        let step2: [[String]] = [["LinkedIn", "https://example.com/ana"], ["Website", "https://example.com"]]
        let s = try await run(page: "workday-avanza", host: "exampleco.wd5.myworkdayjobs.com", advance: true, spec: ["values": step1, "second": step2, "advance": "step1"])
        report("workday", s)
        XCTAssertEqual(s.result["advance"] as? String, "pressed", "the step was pressed once: \(s.result)")
        XCTAssertEqual(s.result["advanced"] as? Bool, true, "the page moved to the next step: \(s.result)")
        XCTAssertEqual(s.filled, s.asked, "every field the plan asked for was filled in both steps: \(s.result)")
        XCTAssertEqual(s.asked, 9, "the first step's six answers, then the second's two and the CV: \(s.result)")
        XCTAssertEqual(s.clicks, ["Save and Continue"], "the only press on the page was «Save and Continue»: Review and Submit stayed untouched")
        XCTAssertEqual(s.submitted, 0)
        XCTAssertEqual(s.uploads.count, 1, "the CV reached the second step's field: \(s.uploads)")
        XCTAssertEqual(s.uploads.first?["head"] as? String, "%PDF-")
    }

    // MARK: the page, the scripts and the probe

    private func run(page: String, host: String, advance: Bool, spec: [String: Any]) async throws -> Summary {
        var scripts = ["form_window", "form_workday", "form"]
        if advance { scripts.append("avanzar_ventana") }
        let configuration = WKWebViewConfiguration()
        for name in scripts {
            configuration.userContentController.addUserScript(
                WKUserScript(source: try resource(name, "js"), injectionTime: .atDocumentEnd, forMainFrameOnly: false, in: Self.world))
        }
        let web = WKWebView(frame: CGRect(x: 0, y: 0, width: 390, height: 844), configuration: configuration)
        // A view outside every window has no layout on some systems, and form.js judges a control by whether it has a box.
        let window = UIWindow(frame: web.frame)
        if let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene { window.windowScene = scene }
        window.rootViewController = UIViewController()
        window.rootViewController?.view.addSubview(web)
        window.makeKeyAndVisible()

        let html = try resource(page, "html").replacingOccurrences(of: "<script src=\"harness.js\"></script>",
                                                                   with: "<script>\(try resource("harness", "js"))</script>")
        let loaded = Loaded()
        web.navigationDelegate = loaded
        web.loadHTMLString(html, baseURL: URL(string: "https://\(host)/"))
        try await loaded.wait()

        var full = spec
        full["file"] = ["name": "cv.pdf", "data": cv]
        let raw = try await web.callAsyncJavaScript(try resource("probe", "js"), arguments: ["spec": full], in: nil, contentWorld: Self.world)
        var summary = Summary()
        summary.result = (raw as? [String: Any]) ?? ["error": "the probe answered \(String(describing: raw))"]
        XCTAssertNil(summary.result["error"], "the probe ran: \(summary.result)")
        for pass in (summary.result["passes"] as? [[String: Any]]) ?? [] {
            summary.filled += pass["done"] as? Int ?? 0
            summary.asked += pass["asked"] as? Int ?? 0
        }
        // The page's own harness records an upload when its change handler has read the file, a moment after it is attached.
        try await Task.sleep(nanoseconds: 1_000_000_000)
        let page = try await web.callAsyncJavaScript(
            "return {uploads: window.uploads, clicks: window.clickLog, submitted: window.submitted}", arguments: [:], in: nil, contentWorld: .page)
        let seen = (page as? [String: Any]) ?? [:]
        summary.uploads = (seen["uploads"] as? [[String: Any]]) ?? []
        summary.clicks = (seen["clicks"] as? [String]) ?? []
        summary.submitted = seen["submitted"] as? Int ?? -1
        window.isHidden = true
        return summary
    }

    private func resource(_ name: String, _ ext: String) throws -> String {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: name, withExtension: ext), "\(name).\(ext) is in the test bundle")
        return try String(contentsOf: url, encoding: .utf8)
    }

    private func report(_ page: String, _ s: Summary) {
        let line = "FILLPROBE \(page) filled=\(s.filled) of \(s.asked) cv_attached=\(s.uploads.isEmpty ? "no" : "yes")"
        print(line)
        XCTContext.runActivity(named: line) { _ in }
        if let path = ProcessInfo.processInfo.environment["FILLPROBE_OUT"], let data = (line + "\n").data(using: .utf8) {
            if let handle = FileHandle(forWritingAtPath: path) {
                handle.seekToEndOfFile(); handle.write(data); handle.closeFile()
            } else {
                FileManager.default.createFile(atPath: path, contents: data)
            }
        }
    }
}

/// Resolves when the page and its inline scripts have loaded; fails when WebKit reports a load error.
private final class Loaded: NSObject, WKNavigationDelegate {
    private var continuation: CheckedContinuation<Void, Error>?
    private var finished: Result<Void, Error>?

    func wait() async throws {
        if let finished { return try finished.get() }
        try await withCheckedThrowingContinuation { continuation = $0 }
    }
    private func end(_ result: Result<Void, Error>) {
        finished = result
        continuation?.resume(with: result)
        continuation = nil
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { end(.success(())) }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { end(.failure(error)) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { end(.failure(error)) }
}
