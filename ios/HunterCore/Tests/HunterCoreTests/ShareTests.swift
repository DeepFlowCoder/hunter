import XCTest
@testable import HunterCore

/// «Mandar a Hunter»: what the extension sends and the sentence it shows (MacLinkTests: how it is signed).
final class ShareTests: XCTestCase {
    let endpoint = Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")

    func testTheRequestCarriesOnlyTheSharedPage() throws {
        let item = SharedItem(url: "https://careers.example/jobs/1", text: "Backend Engineer en Nuevo Co")
        let request = try ShareRequest.make(endpoint: endpoint, item: item)
        XCTAssertEqual(request.url?.absoluteString, "https://mac-ejemplo.colas-alfa.ts.net/api/extensiones/compartir")
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
        XCTAssertNil(request.value(forHTTPHeaderField: "Cookie"))
        let sent = try JSONDecoder().decode([String: String].self, from: try XCTUnwrap(request.httpBody))
        XCTAssertEqual(sent, ["url": "https://careers.example/jobs/1", "text": "Backend Engineer en Nuevo Co"])
    }

    func testAShareWithoutTextSendsNoTextField() throws {
        let request = try ShareRequest.make(endpoint: endpoint, item: SharedItem(url: "https://a.example/x", text: nil))
        let sent = try JSONDecoder().decode([String: String].self, from: try XCTUnwrap(request.httpBody))
        XCTAssertEqual(sent, ["url": "https://a.example/x"])
    }

    func testTheFirstWebAddressWinsOverAFileAndTextsAreJoined() {
        let item = SharedItem.choose(urls: [URL(string: "file:///tmp/a.pdf")!, URL(string: "https://x.example/j")!, URL(string: "https://y.example")!],
                                     texts: ["  Hola ", "", "Mundo"])
        XCTAssertEqual(item, SharedItem(url: "https://x.example/j", text: "Hola\nMundo"))
        XCTAssertTrue(SharedItem.choose(urls: [URL(string: "file:///tmp/a.pdf")!], texts: [" "]).isEmpty)
    }

    func testTheMacsOwnSentenceIsShownAsItCame() {
        let saved = Data(#"{"ok":true,"mensaje":"Lista en Decidir."}"#.utf8)
        XCTAssertEqual(ShareOutcome.interpret(status: 200, data: saved), ShareOutcome(saved: true, sentence: "Lista en Decidir."))
        let refused = Data(#"{"ok":false,"mensaje":"Faltan datos de la vacante: abre Hunter y pega su descripción."}"#.utf8)
        XCTAssertEqual(ShareOutcome.interpret(status: 422, data: refused),
                       ShareOutcome(saved: false, sentence: "Faltan datos de la vacante: abre Hunter y pega su descripción."))
    }

    func testAnUnknownCredentialAnOutageAndAnUnreadableAnswerEachHaveTheirOwnSentence() {
        XCTAssertEqual(ShareOutcome.interpret(status: 401, data: Data(#"{"error":"x"}"#.utf8)), .unpaired)
        XCTAssertEqual(ShareOutcome.interpret(status: 502, data: Data()), .outage)
        XCTAssertEqual(ShareOutcome.interpret(status: 500, data: Data("<html>".utf8)), .failed)
        XCTAssertEqual(ShareOutcome.interpret(NSError(domain: NSURLErrorDomain, code: NSURLErrorCannotConnectToHost)), .outage)
        XCTAssertEqual(ShareOutcome.interpret(NSError(domain: NSURLErrorDomain, code: NSURLErrorTimedOut)), .slow)
        XCTAssertEqual(ShareOutcome.interpret(NSError(domain: "x", code: 1)), .failed)
        XCTAssertEqual(ShareOutcome.interpret(MacRefusal.notYourMac), .notYourMac)
        XCTAssertEqual(ShareOutcome.interpret(MacRefusal.unpaired), .unpaired)
        XCTAssertEqual(ShareOutcome.interpret(MacRefusal.outage), .outage)
    }

    func testASavedAnswerOnAnErrorStatusIsNotSaved() {
        XCTAssertFalse(ShareOutcome.interpret(status: 422, data: Data(#"{"ok":true,"mensaje":"x"}"#.utf8)).saved)
    }

    func testALinkedInJobThatNamesNoRoleComesBackWithTheTwoFieldsToConfirm() throws {
        let asked = Data(#"{"ok":false,"mensaje":"Confirma el puesto y la empresa para guardarla.","pide":{"puesto":"Backend Engineer","empresa":"Nuevo Co"}}"#.utf8)
        let outcome = ShareOutcome.interpret(status: 422, data: asked)
        XCTAssertFalse(outcome.saved)
        XCTAssertEqual(outcome.ask, RoleAsk(puesto: "Backend Engineer", empresa: "Nuevo Co"))
        XCTAssertNil(ShareOutcome.interpret(status: 200, data: Data(#"{"ok":true,"mensaje":"x","pide":{"puesto":"a","empresa":"b"}}"#.utf8)).ask)
        XCTAssertFalse(RoleAsk(puesto: "  ", empresa: "Nuevo Co").isComplete)
        XCTAssertTrue(RoleAsk(puesto: "A", empresa: "B").isComplete)
    }

    func testTheConfirmedFieldsTravelWithTheSameShare() throws {
        let item = SharedItem(url: "https://www.linkedin.com/jobs/view/1/", text: "Mira esta vacante")
        let request = try ShareRequest.make(endpoint: endpoint, item: item, role: RoleAsk(puesto: "Backend Engineer", empresa: "Nuevo Co"))
        let sent = try JSONDecoder().decode([String: String].self, from: try XCTUnwrap(request.httpBody))
        XCTAssertEqual(sent["puesto"], "Backend Engineer")
        XCTAssertEqual(sent["empresa"], "Nuevo Co")
        XCTAssertEqual(sent["text"], "Mira esta vacante")
    }
}
