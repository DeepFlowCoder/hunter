import XCTest
@testable import HunterCore

final class NoticeTests: XCTestCase {
    private let placeholder = "Hunter tiene algo para ti"
    private let mac = Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")

    func testTheMacsSentenceReplacesThePlaceholderWithItsSafePiecesOnly() {
        let answer = Data(#"{"frase":"Va bien · 2 decisiones · Entrevista: Kiln","hecha":"2026-12-01T06:31:00-06:00"}"#.utf8)
        XCTAssertEqual(Notice.body(current: placeholder, status: 200, data: answer),
                       "Va bien · 2 decisiones · Abre Hunter para ver más")
        let none = Data(#"{"frase":null,"hecha":null}"#.utf8)
        for (status, data) in [(200, none), (200, Data("{".utf8)), (401, answer), (503, answer), (nil, nil)] as [(Int?, Data?)] {
            XCTAssertEqual(Notice.body(current: placeholder, status: status, data: data), placeholder)
        }
        XCTAssertEqual(Notice.body(current: placeholder, status: 200, data: Data(#"{"frase":"  ","hecha":null}"#.utf8)),
                       placeholder)
    }

    func testTheLockScreenNeverShowsACompanyOrAPieceNotListedAsSafe() {
        // Sentence shapes of tooling/daily_notice.py's summary, with invented companies.
        XCTAssertEqual(Notice.lockScreenText("Entrevista: Kiln · Responde a Nuevo Co"), "Abre Hunter para ver más")
        XCTAssertEqual(Notice.lockScreenText("3 se atoraron · 1 respondió · Kiln vence el 12"),
                       "3 se atoraron · 1 respondió · Abre Hunter para ver más")
        XCTAssertEqual(Notice.lockScreenText("Va bien"), "Va bien · Abre Hunter para ver más")
    }

    func testTheMacsAnswerToSwitchingNoticesOnSaysWhetherItHoldsAnAppleKey() {
        XCTAssertTrue(Notice.hasKey(data: Data(#"{"llave":true,"activo":true}"#.utf8)))
        for data in [#"{"llave":false,"activo":true}"#, "{", #"{"activo":true}"#] {
            XCTAssertFalse(Notice.hasKey(data: Data(data.utf8)))
        }
        XCTAssertFalse(Notice.hasKey(data: nil))
    }

    func testTheSentenceRequestGoesToTheSentenceRouteWithNoCredentialOfItsOwn() {
        // MacLink signs it once the Mac proved itself; nothing fixed rides on the request.
        let request = Notice.sentenceRequest(endpoint: mac)
        XCTAssertEqual(request.url?.absoluteString, "https://mac-ejemplo.colas-alfa.ts.net/api/extensiones/frase")
        XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
        XCTAssertEqual(request.httpMethod, "GET")
        let post = Notice.post(mac.noticesOn, json: ["token": "ab"])
        XCTAssertNil(post.value(forHTTPHeaderField: "Authorization"))
        XCTAssertEqual(post.httpMethod, "POST")
    }

    func testTheDeviceTokenIsLowercaseHex() {
        XCTAssertEqual(Notice.hex(Data([0x00, 0xAB, 0x0F, 0xFF])), "00ab0fff")
    }

    func testThePairedAddressTravelsToTheExtensionsThroughTheGroupDefaults() throws {
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "notice-tests-\(UUID().uuidString)"))
        XCTAssertNil(SharedStore.endpoint(in: defaults))
        SharedStore.save(Endpoint(host: "hunter-ci.test", secure: false, port: 8080), in: defaults)
        XCTAssertEqual(SharedStore.endpoint(in: defaults), Endpoint(host: "hunter-ci.test", secure: false, port: 8080))
        SharedStore.save(mac, in: defaults)
        XCTAssertEqual(SharedStore.endpoint(in: defaults), mac)
        SharedStore.forgetAddress(in: defaults)
        XCTAssertNil(SharedStore.endpoint(in: defaults))
    }

    func testTheNoticeRoutesAreTheMacsExtensionRoutes() {
        XCTAssertEqual(mac.noticesOn.path, "/api/extensiones/aviso/activar")
        XCTAssertEqual(mac.noticesOff.path, "/api/extensiones/aviso/desactivar")
        XCTAssertEqual(mac.noticesTest.path, "/api/extensiones/aviso/probar")
    }
}
