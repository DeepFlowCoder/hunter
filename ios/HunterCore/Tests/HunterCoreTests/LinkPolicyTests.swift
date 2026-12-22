import XCTest
@testable import HunterCore

/// Hunter's own address stays in the app, every other address leaves it, and linkedin.com never opens in the app.
/// The expectations mirror tests/test_ventana.py's cases for Destino.
final class LinkPolicyTests: XCTestCase {
    let home = URL(string: "https://mac-ejemplo.colas-alfa.ts.net/")!

    func dest(_ s: String) -> LinkDestination { LinkPolicy.destination(for: URL(string: s)!, home: home) }

    func testHuntersOwnPagesStayInside() {
        XCTAssertEqual(dest("https://mac-ejemplo.colas-alfa.ts.net/decidir"), .inside)
        XCTAssertEqual(dest("https://MAC-EJEMPLO.colas-alfa.ts.net:443/vacante?k=1"), .inside)
    }

    func testAnotherHostPortOrSchemeGoesToSafari() {
        XCTAssertEqual(dest("https://example.com/job"), .safari)
        XCTAssertEqual(dest("https://mac-ejemplo.colas-alfa.ts.net:8443/"), .safari)
        XCTAssertEqual(dest("http://mac-ejemplo.colas-alfa.ts.net/"), .safari)
        XCTAssertEqual(dest("https://evil-mac-ejemplo.colas-alfa.ts.net/"), .safari)
        XCTAssertEqual(dest("mailto:someone@example.com"), .safari)
    }

    func testLinkedInNeverOpensInsideTheApp() {
        XCTAssertEqual(dest("https://www.linkedin.com/jobs/view/1"), .safari)
        XCTAssertEqual(dest("https://linkedin.com/in/someone"), .safari)
        XCTAssertEqual(dest("https://LinkedIn.com./jobs"), .safari)
        let linkedinHome = URL(string: "https://www.linkedin.com/")!
        XCTAssertEqual(LinkPolicy.destination(for: URL(string: "https://www.linkedin.com/jobs")!, home: linkedinHome), .safari)
        XCTAssertEqual(dest("https://notlinkedin.com/"), .safari)  // an ordinary host, still Safari, never inside
    }

    func testPageLocalSchemesStayInsideAndRunnableOnesOpenNothing() {
        XCTAssertEqual(dest("about:blank"), .inside)
        XCTAssertEqual(dest("blob:https://mac-ejemplo.colas-alfa.ts.net/abc"), .inside)
        for s in ["javascript:alert(1)", "file:///etc/passwd", "tel:5551234", "hunter://x", "itms-apps://x"] {
            XCTAssertEqual(dest(s), .ignore, s)
        }
    }

    // Mirrors tests/test_ventana.py's cases for Destino.esAdjunto.
    func testAttachmentsAreRecognisedByTheirDisposition() {
        XCTAssertTrue(LinkPolicy.isAttachment(contentDisposition: "attachment; filename=\"cv.pdf\""))
        XCTAssertTrue(LinkPolicy.isAttachment(contentDisposition: "  ATTACHMENT"))
        XCTAssertFalse(LinkPolicy.isAttachment(contentDisposition: "inline"))
        XCTAssertFalse(LinkPolicy.isAttachment(contentDisposition: nil))
    }

    func testADownloadNameKeepsNoPathAndIsNeverEmpty() {
        XCTAssertEqual(LinkPolicy.downloadName("CV Ana.pdf"), "CV Ana.pdf")
        XCTAssertEqual(LinkPolicy.downloadName("../../Library/x.zip"), "x.zip")
        XCTAssertEqual(LinkPolicy.downloadName(".."), "Hunter")
        XCTAssertEqual(LinkPolicy.downloadName(""), "Hunter")
    }
}
