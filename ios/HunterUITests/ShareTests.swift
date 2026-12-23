import XCTest

/// «Mandar a Hunter» from Safari's share sheet, against Hunter's real server on the CI runner (tests/ios_server.py).
/// Runs after JourneyTests (XCTest runs classes alphabetically) because the app is paired there: pairing is
/// single-use, and the extension reads the Mac's host and the extensions credential that pairing left.
///
/// The address is a synthetic posting that the workflow opens in Safari (HUNTER_PAGE) and that Safari cannot load: the server's page client answers it
/// itself, so nothing leaves the runner, and an unloaded page still has its address in the share sheet.
final class ShareTests: XCTestCase {
    func testShareFromSafari() throws {
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        // The workflow opened the address in Safari before the journey (xcrun simctl openurl), so Safari is brought
        // forward as it is: launch() would restart it on its start page, and Safari's address bar has no stable
        // accessibility name to type into across iOS versions.
        safari.activate()
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 30), "Safari comes to the front")
        keep(safari, "1-safari")

        XCTContext.runActivity(named: "Share it with Mandar a Hunter") { _ in
            let share = safari.buttons["ShareButton"].firstMatch
            if !share.waitForExistence(timeout: 30) {
                // Newer Safari keeps Share behind its page menu.
                let menu = safari.buttons.matching(NSPredicate(format: "identifier CONTAINS[c] 'menu' OR label CONTAINS[c] 'menu' OR label CONTAINS[c] 'more'")).firstMatch
                if menu.exists { menu.tap() }
                let entry = safari.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'share' OR label CONTAINS[c] 'compartir'")).firstMatch
                XCTAssertTrue(entry.waitForExistence(timeout: 10), "Safari offers Share\n" + safari.debugDescription)
                entry.tap()
            } else {
                share.tap()
            }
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
            app.buttons.matching(NSPredicate(format: "label == 'Done' OR label == 'OK' OR label == 'Aceptar'")).firstMatch.tap()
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
