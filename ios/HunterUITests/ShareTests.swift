import XCTest

/// «Mandar a Hunter» from Safari's share sheet, against Hunter's real server on the CI runner (tests/ios_server.py).
/// Runs after JourneyTests (XCTest runs classes alphabetically) because the app is paired there: pairing is
/// single-use, and the extension reads the Mac's host and the extensions key that pairing left.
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
            let sheet = safari.otherElements["ActivityListView"]
            XCTAssertTrue(openShareSheet(in: safari, sheet: sheet), "the share sheet opens\n" + safari.debugDescription)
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

    /// Opens Safari's share sheet from its toolbar. On a fresh simulator Safari shows a tip popover («View Bookmarks,
    /// Share Menu, and Open Tabs») over the toolbar two to three seconds after the page has loaded, later than the test
    /// first reaches the toolbar. While it is up a tap on the toolbar only closes it, so the first try waits for the tip
    /// and closes it with its own button, every try checks it is closed before Share is looked for, and a try whose tap
    /// opened nothing is made again, up to four tries.
    private func openShareSheet(in safari: XCUIApplication, sheet: XCUIElement) -> Bool {
        let share = safari.buttons["ShareButton"].firstMatch
        // iOS 27's bottom bar names the same menu «Page Menu», identifier MoreMenuButton; iOS 26 names it «More».
        let more = safari.buttons.matching(NSPredicate(format: "identifier == 'MoreMenuButton' OR label == 'More'")).firstMatch
        // The compact bar keeps Share in «More», whose rows come as cells or buttons. Static text is left out because
        // the tip's own text names the Share menu, and tapping it opens nothing.
        let shareItem = safari.descendants(matching: .any).matching(NSCompoundPredicate(andPredicateWithSubpredicates: [
            NSPredicate(format: "elementType != %lu", XCUIElement.ElementType.staticText.rawValue),
            NSPredicate(format: "label CONTAINS[c] 'share' OR label CONTAINS[c] 'compartir' OR identifier CONTAINS[c] 'share'"),
        ])).firstMatch
        for attempt in 0..<4 {
            closeTip(in: safari, waitingUpTo: attempt == 0 ? 20 : 0)
            if share.exists {
                share.tap()
            } else {
                guard more.waitForExistence(timeout: 30) else { continue }
                more.tap()
                guard shareItem.waitForExistence(timeout: 5) else {
                    let dismiss = safari.otherElements["PopoverDismissRegion"].firstMatch
                    if dismiss.exists { dismiss.tap() }
                    continue
                }
                shareItem.tap()
            }
            if sheet.waitForExistence(timeout: 30) { return true }
        }
        return false
    }

    /// Waits up to `wait` seconds for Safari's tip, closes it if it is up and checks it is closed; a close tap that was
    /// dropped is made again. The tip counts as up while its close button can be hit, which is what a tap meets.
    private func closeTip(in safari: XCUIApplication, waitingUpTo wait: TimeInterval) {
        let close = safari.otherElements["TipView"].buttons["xmark.circle.fill"].firstMatch
        var up = wait > 0 ? XCTWaiter().wait(for: [hittable(close, true)], timeout: wait) == .completed : close.isHittable
        if up { keep(safari, "1b-tip") }
        for _ in 0..<4 where up {
            close.tap()
            up = XCTWaiter().wait(for: [hittable(close, false)], timeout: 5) != .completed
        }
        // The check reads no second time: the tip can come up between two readings. One that comes up after the reading
        // above is closed by the next toolbar tap, whose try is then made again.
        XCTAssertFalse(up, "Safari's tip is closed before Share is looked for\n" + safari.debugDescription)
    }

    /// An expectation is waited on once, so each wait makes its own.
    private func hittable(_ element: XCUIElement, _ value: Bool) -> XCTNSPredicateExpectation {
        XCTNSPredicateExpectation(predicate: NSPredicate(format: "hittable == %@", NSNumber(value: value)), object: element)
    }

    /// The share sheet's apps row names an extension after its app, so the entry is the cell «Hunter»; the extension's
    /// own sheet is the one titled «Mandar a Hunter». Another process draws the sheet's content after Safari's frame of
    /// it is up: on the iOS 27.2 simulator the row was still zero by zero for seconds, and a swipe on it failed, so the
    /// entry is waited for first and the row is scrolled only when it does not show the entry by then.
    private func findShareEntry(in app: XCUIApplication, sheet: XCUIElement) -> XCUIElement {
        let entry = app.cells.matching(NSPredicate(format: "identifier == 'shareCell' AND label == 'Hunter'")).firstMatch
        if entry.waitForExistence(timeout: 30) { return entry }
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
