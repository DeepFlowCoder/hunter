import XCTest

/// «Mandar a Hunter» from Safari's share sheet, against Hunter's real server on the CI runner (tests/ios_server.py).
/// Runs after JourneyTests (XCTest runs classes alphabetically) because the app is paired there: pairing is
/// single-use, and the extension reads the Mac's host and the extensions credential that pairing left.
///
/// The address is a synthetic posting (HUNTER_PAGE) that Safari cannot load: the server's page client answers it
/// itself, so nothing leaves the runner, and an unloaded page still has its address in the share sheet.
final class ShareTests: XCTestCase {
    func testShareFromSafari() throws {
        let page = try XCTUnwrap(ProcessInfo.processInfo.environment["HUNTER_PAGE"], "the CI step passes HUNTER_PAGE")
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        safari.launch()

        XCTContext.runActivity(named: "Open the posting's address in Safari") { _ in
            let bar = safari.buttons["URL"].firstMatch
            XCTAssertTrue(bar.waitForExistence(timeout: 30), "Safari shows its address bar")
            bar.tap()
            let field = safari.textFields["URL"].firstMatch
            XCTAssertTrue(field.waitForExistence(timeout: 10))
            field.typeText(page + "\n")
            keep(safari, "1-safari")
        }

        XCTContext.runActivity(named: "Share it with Mandar a Hunter") { _ in
            let share = safari.buttons["ShareButton"].firstMatch
            XCTAssertTrue(share.waitForExistence(timeout: 30), "Safari offers Share")
            share.tap()
            let sheet = safari.otherElements["ActivityListView"]
            XCTAssertTrue(sheet.waitForExistence(timeout: 30), "the share sheet opens")
            let entry = findShareEntry(in: safari, sheet: sheet)
            keep(safari, "2-share-sheet")
            XCTAssertTrue(entry.exists, "the sheet lists Mandar a Hunter")
            entry.tap()
        }

        XCTContext.runActivity(named: "The sheet answers in Spanish that the role is in Decidir") { _ in
            let message = safari.staticTexts["share-message"].firstMatch
            XCTAssertTrue(message.waitForExistence(timeout: 90), "the extension answers")
            XCTAssertEqual(message.label, "Lista en Decidir.")
            keep(safari, "3-answer")
            safari.buttons["share-done"].firstMatch.tap()
        }
    }

    /// New share extensions sit at the end of the apps row, so the row is scrolled; if it is still not there it is
    /// switched on under «Más».
    private func findShareEntry(in app: XCUIApplication, sheet: XCUIElement) -> XCUIElement {
        let entry = app.buttons["Mandar a Hunter"].firstMatch
        for _ in 0..<6 where !entry.exists {
            app.collectionViews.firstMatch.swipeLeft()
        }
        if entry.exists { return entry }
        let more = app.buttons["Más"].firstMatch
        if more.exists {
            more.tap()
            let toggle = app.switches["Mandar a Hunter"].firstMatch
            if toggle.waitForExistence(timeout: 10), toggle.value as? String == "0" { toggle.tap() }
            app.buttons["Aceptar"].firstMatch.tap()
        }
        return entry
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
