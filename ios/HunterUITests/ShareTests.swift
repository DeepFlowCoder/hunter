import XCTest

/// «Mandar a Hunter» from Safari's share sheet, against Hunter's real server on the CI runner (tests/ios_server.py).
/// Runs after JourneyTests (XCTest runs classes alphabetically) because the app is paired there: pairing is
/// single-use, and the extension reads the Mac's host and the extensions credential that pairing left.
///
/// The address is a synthetic posting that the test opens in Safari (HUNTER_PAGE from the workflow) and that Safari cannot load: the server's page client answers it
/// itself, so nothing leaves the runner, and an unloaded page still has its address in the share sheet.
final class ShareTests: XCTestCase {
    func testShareFromSafari() throws {
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        // The address is opened through the system rather than typed: Safari's address bar has no stable
        // accessibility name across iOS versions, and launch() would only show its start page.
        safari.activate()
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 30), "Safari comes to the front")
        let page = try XCTUnwrap(ProcessInfo.processInfo.environment["HUNTER_PAGE"].flatMap(URL.init(string:)), "HUNTER_PAGE names the posting address")
        XCUIDevice.shared.system.open(page)
        safari.activate()
        keep(safari, "1-safari")

        XCTContext.runActivity(named: "Share it with Mandar a Hunter") { _ in
            // Safari shows a tip popover («View Bookmarks, Share Menu, and Open Tabs») over its toolbar on a fresh
            // simulator; while it is up the first tap on the toolbar only dismisses it.
            let tip = safari.buttons["xmark.circle.fill"].firstMatch
            if tip.waitForExistence(timeout: 5) { tip.tap() }
            let share = safari.buttons["ShareButton"].firstMatch
            if !share.waitForExistence(timeout: 30) {
                // The compact bar keeps Share in «More»; the page menu only holds page actions. Menu rows come as
                // cells or buttons, so look at every element type, and close a menu that has no Share before the next.
                let shareItem = safari.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS[c] 'share' OR label CONTAINS[c] 'compartir' OR identifier CONTAINS[c] 'share'")).firstMatch
                for opener in ["More", "Page Menu"] where !shareItem.exists {
                    let button = safari.buttons[opener].firstMatch
                    guard button.exists else { continue }
                    button.tap()
                    if shareItem.waitForExistence(timeout: 5) { break }
                    let dismiss = safari.otherElements["PopoverDismissRegion"].firstMatch
                    if dismiss.exists { dismiss.tap() }
                }
                XCTAssertTrue(shareItem.exists, "Safari offers Share\n" + safari.debugDescription)
                shareItem.tap()
            } else {
                share.tap()
            }
            let sheet = safari.otherElements["ActivityListView"]
            XCTAssertTrue(sheet.waitForExistence(timeout: 30), "the share sheet opens")
            let entry = findShareEntry(in: safari, sheet: sheet)
            keep(safari, "2-share-sheet")
            XCTAssertTrue(entry.exists, "the sheet lists the Hunter extension")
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

    /// The share sheet's apps row names an extension after its app, so the entry is the cell «Hunter»; the extension's
    /// own sheet is the one titled «Mandar a Hunter». A row that does not show it yet is scrolled.
    private func findShareEntry(in app: XCUIApplication, sheet: XCUIElement) -> XCUIElement {
        let entry = app.cells.matching(NSPredicate(format: "identifier == 'shareCell' AND label == 'Hunter'")).firstMatch
        for _ in 0..<6 where !entry.exists {
            app.collectionViews["activityCollectionView"].swipeLeft()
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
