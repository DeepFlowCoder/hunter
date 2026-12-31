import Darwin
import XCTest

/// The iPhone app against Hunter's real server on the CI runner, over a synthetic search (tests/ios_server.py):
/// pair with the Mac's typed code (the test host is not a `*.ts.net` name, so the app asks first), deal Por decidir as
/// the native deck by swiping, read what the Mac recorded, bring a refused card back, then the away rules, the share
/// sheet of a download, the Mac-not-answering screen and an impostor on the Mac's address (tests/ios_impostor.py),
/// which must get nothing but a challenge. One journey, because pairing is single-use and the later steps need the
/// paired phone.
///
/// Face ID is answered here, and only where the step expects its prompt. Whether it was asked is read from the
/// app's own request count, because the simulator answers a prompt faster than the lock screen can be seen.
final class JourneyTests: XCTestCase {
    func testPairThenDecideLeaveAndComeBack() throws {
        let env = ProcessInfo.processInfo.environment
        let host = try XCTUnwrap(env["HUNTER_HOST"], "the CI step passes HUNTER_HOST")
        let code = try XCTUnwrap(env["HUNTER_CODE"], "the CI step passes HUNTER_CODE")
        let download = try XCTUnwrap(env["HUNTER_DOWNLOAD"], "the CI step passes HUNTER_DOWNLOAD")
        let pairA = try XCTUnwrap(env["HUNTER_PAIR_A"], "the CI step passes the two roles of one company")
        let pairB = try XCTUnwrap(env["HUNTER_PAIR_B"], "the CI step passes the two roles of one company")
        let impostor = try XCTUnwrap(env["HUNTER_IMPOSTOR_PORT"], "the CI step passes the impostor's port")
        let app = XCUIApplication()
        app.launchArguments = ["-HunterUITest"]
        let week = app.staticTexts["deck-week"]
        let pages = app.webViews.firstMatch
        let tabs = ["tab-decide", "tab-curso", "tab-despues", "tab-historial"]
        var tabHeights: [String: CGFloat] = [:]

        XCTContext.runActivity(named: "Pair by code, pass Face ID, open Por decidir") { _ in
            app.launch()
            XCTAssertTrue(app.textFields["host-field"].waitForExistence(timeout: 30), "the pairing screen shows first")
            enter(host, into: "host-field", in: app)
            enter(code, into: "code-field", in: app)
            keep(app, "1-pairing")
            app.buttons["pair-button"].tap()
            // iOS 26 lists a SwiftUI alert's button twice, one nested in the other with the same name and frame,
            // and a tap needs a single match.
            let confirm = app.alerts.buttons["Emparejar de todos modos"].firstMatch
            XCTAssertTrue(confirm.waitForExistence(timeout: 10), "a name outside .ts.net is asked about before the code is sent")
            keep(app, "1b-confirm-host")
            confirm.tap()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30), "reading the key back asks Face ID")
            XCTAssertTrue(matchFace(until: week, timeout: 90), "the deck opens after Face ID, the week's sentence above it")
            XCTAssertTrue(card(app).waitForExistence(timeout: 60), "the first role is on top")
            XCTAssertFalse(week.label.isEmpty, "the week's sentence is above the deck once it has loaded")
            XCTAssertTrue(app.buttons["deck-apply"].exists, "the first role is above the apply threshold: Postular is offered")
            // tests/ios_server.py dates the first role's posting 40 days back, past the 30 of «Puede estar cerrada».
            let warning = app.staticTexts["deck-chip-warn"].firstMatch
            XCTAssertTrue(warning.exists, "the first role's month-old posting is drawn as a warning chip")
            XCTAssertEqual(warning.label, "Puede estar cerrada: publicada hace 40 días")
            keep(app, "2-deck")
            for id in tabs { tabHeights[id] = app.buttons[id].frame.height }
            XCTAssertFalse(XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists,
                           "no notification permission prompt before «Avisarme en este iPhone»")
        }

        let first = topTitle(app)
        XCTContext.runActivity(named: "Leaving sends the waiting decision at once") { _ in
            card(app).swipeLeft()
            XCTAssertNotNil(waitTitle(app, notEqualTo: first), "the card leaves with the gesture")
            XCTAssertTrue(app.staticTexts["deck-notice"].label.hasPrefix("Descartada"), app.staticTexts["deck-notice"].label)
            // A decision goes after 8 s. Leaving the app sends it at once; ending the app 6 s later leaves no time
            // for the timer, so only the send on leaving can have recorded it.
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 6)
            app.terminate()
        }

        XCTContext.runActivity(named: "A new start asks Face ID, and the Mac no longer deals the role that was sent") { _ in
            app.launch()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30), "opening the app asks Face ID")
            XCTAssertTrue(matchFace(until: week, timeout: 90))
            XCTAssertTrue(card(app).waitForExistence(timeout: 60))
            XCTAssertNotEqual(topTitle(app), first, "the Mac recorded the decision the app sent when it left")
        }

        XCTContext.runActivity(named: "A swipe up waits eight seconds, then the Mac lists the role under Después") { _ in
            let later = topTitle(app)
            card(app).swipeUp()
            XCTAssertNotNil(waitTitle(app, notEqualTo: later))
            XCTAssertTrue(app.staticTexts["deck-notice"].label.hasPrefix("En 7 días"), app.staticTexts["deck-notice"].label)
            XCTAssertTrue(app.buttons["deck-undo"].exists, "Deshacer shows while the decision waits")
            Thread.sleep(forTimeInterval: 12)
            XCTAssertFalse(app.buttons["deck-undo"].exists, "Deshacer is gone once the decision was sent")
            app.buttons["tab-despues"].tap()
            let row = pages.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", later)).firstMatch
            // The page draws only the rows near the screen, so the list is scrolled until the role shows.
            var scrolls = 0
            while !row.waitForExistence(timeout: 8) && scrolls < 12 {
                pages.swipeUp()
                scrolls += 1
            }
            XCTAssertTrue(row.exists, "Después, Hunter's own page, lists \(later)")
            keep(app, "3-despues")
            app.buttons["tab-decide"].tap()
            XCTAssertTrue(card(app).waitForExistence(timeout: 10))
        }

        XCTContext.runActivity(named: "Deshacer brings the card back") { _ in
            let title = topTitle(app)
            card(app).swipeLeft()
            XCTAssertNotNil(waitTitle(app, notEqualTo: title))
            app.buttons["deck-undo"].tap()
            XCTAssertEqual(waitTitle(app, equalTo: title), title, "the same card is back on top")
        }

        XCTContext.runActivity(named: "A second Postular at one company comes back with the Mac's sentence") { _ in
            // Two roles of one company, both above the threshold (the CI step names them): the Mac prepares the first
            // chosen and refuses the second for want of the same-company confirmation, which only the app's sheet then gives.
            var chosen = 0
            for _ in 0..<14 where chosen < 2 {
                let title = topTitle(app)
                if title == pairA || title == pairB {
                    card(app).swipeRight()
                    chosen += 1
                } else {
                    card(app).swipeLeft()
                }
                XCTAssertNotNil(waitTitle(app, notEqualTo: title))
            }
            XCTAssertEqual(chosen, 2, "both roles of the pair were dealt")
            let warning = card(app).staticTexts["deck-same-warning"]
            XCTAssertTrue(warning.waitForExistence(timeout: 40), "the refused card comes back carrying the Mac's warning")
            XCTAssertEqual(topTitle(app), pairB)
            XCTAssertTrue(warning.label.contains("misma empresa"), warning.label)
            XCTAssertFalse(card(app).staticTexts["deck-card-note"].exists, "the checkbox sentence of the web is not shown")
            keep(app, "4-refused")
        }

        XCTContext.runActivity(named: "Postular on that card asks «¿Postular también a esta?» and only its yes decides") { _ in
            let title = topTitle(app)
            app.buttons["deck-apply"].tap()
            let sheet = app.descendants(matching: .any).matching(identifier: "deck-same-sheet").firstMatch
            XCTAssertTrue(sheet.waitForExistence(timeout: 10), "the sheet opens")
            XCTAssertTrue(app.buttons["deck-same-yes"].exists && app.buttons["deck-same-cancel"].exists)
            keep(app, "4b-same-sheet")
            app.buttons["deck-same-cancel"].tap()
            XCTAssertTrue(card(app).waitForExistence(timeout: 5))
            XCTAssertEqual(topTitle(app), title, "Cancelar decides nothing: the card stays")
            app.buttons["deck-apply"].tap()
            XCTAssertTrue(app.buttons["deck-same-yes"].waitForExistence(timeout: 10))
            app.buttons["deck-same-yes"].tap()
            XCTAssertNotNil(waitTitle(app, notEqualTo: title), "the yes sends the decision: the card leaves")
            XCTAssertTrue(app.staticTexts["deck-notice"].label.hasPrefix("Postular"), app.staticTexts["deck-notice"].label)
            keep(app, "4c-same-yes")
        }

        XCTContext.runActivity(named: "A role below the apply threshold has no Postular by swipe; its case opens on the Mac's page") { _ in
            var swipes = 0
            while app.buttons["deck-apply"].exists && swipes < 10 {
                let title = topTitle(app)
                card(app).swipeLeft()
                _ = waitTitle(app, notEqualTo: title)
                swipes += 1
            }
            XCTAssertTrue(app.buttons["deck-case"].exists, "its third button is Ver el caso, not Postular")
            let title = topTitle(app)
            card(app).swipeRight()
            Thread.sleep(forTimeInterval: 2)
            XCTAssertEqual(topTitle(app), title, "the card stays")
            XCTAssertTrue(card(app).staticTexts["deck-card-note"].exists, "and says why")
            XCTAssertFalse(card(app).buttons["deck-see-case"].exists, "Ver el caso is the bar's button, not also a link")
            keep(app, "5-below-threshold")
            app.buttons["deck-case"].tap()
            let page = pages.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", title)).firstMatch
            XCTAssertTrue(page.waitForExistence(timeout: 60), "the role's page on the Mac, where Postular de todos modos lives")
            app.buttons["tab-decide"].tap()
        }

        XCTContext.runActivity(named: "A short trip does not ask Face ID again") { _ in
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 15)
            app.activate()
            XCTAssertTrue(week.waitForExistence(timeout: 15), "back inside five minutes shows the deck")
            Thread.sleep(forTimeInterval: 5)
            XCTAssertEqual(asks(app), 1, "no Face ID after a short trip")
            keep(app, "6-short-trip")
        }

        XCTContext.runActivity(named: "Five minutes away asks Face ID again") { _ in
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 305)
            app.activate()
            keep(app, "7a-back")
            let seen = asks(app)
            XCTAssertTrue(waitAsks(app, 2, timeout: 20), "coming back after five minutes asks Face ID again; asks read \(seen)")
            keep(app, "7-locked")
            XCTAssertTrue(matchFace(until: week, timeout: 90), "Face ID opens the deck again")
        }

        XCTContext.runActivity(named: "A download opens the share sheet, and leaving closes it") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestStartPath", download]
            app.launch()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30))
            XCTAssertTrue(matchFace(until: pages, timeout: 90))
            let sheet = app.otherElements["ActivityListView"]
            XCTAssertTrue(sheet.waitForExistence(timeout: 60), "the CV goes to the share sheet")
            keep(app, "8-share-sheet")
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 3)
            app.activate()
            keep(app, "8b-back")
            // Looked at once, right after returning: the test's start address is the download itself, so WebKit may
            // restart that load a few seconds later and present a new sheet, which is not this one outliving the trip.
            XCTAssertFalse(sheet.exists, "the sheet does not outlive leaving the app")
        }

        XCTContext.runActivity(named: "Avisarme en este iPhone asks permission, and the Mac keeps Apple's address") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestStartPath", "/ajustes/telefono"]
            app.launch()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30))
            XCTAssertTrue(matchFace(until: pages, timeout: 90))
            let button = app.webViews.buttons["Avisarme en este iPhone"].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 60), "the page inside the app offers the notice button")
            let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
            XCTAssertFalse(springboard.alerts.firstMatch.exists, "no prompt until the button is pressed")
            XCTAssertTrue(scrollClearOfTabBar(app, button), "the notice button is above the bottom tab bar before it is tapped")
            button.tap()
            let prompt = springboard.alerts.firstMatch
            XCTAssertTrue(prompt.waitForExistence(timeout: 30), "pressing the button asks notification permission")
            let allow = prompt.buttons.allElementsBoundByIndex.first { ["Allow", "Permitir"].contains($0.label) }
            XCTAssertNotNil(allow, "the prompt offers to allow")
            allow?.tap()
            // The CI Mac holds no Apple key, so the app says the address was kept but the key is still missing.
            XCTAssertTrue(app.webViews.staticTexts.containing(NSPredicate(format: "label BEGINSWITH %@",
                              "Avisos activados en este iPhone, pero tu Mac aún no tiene la llave")).firstMatch
                              .waitForExistence(timeout: 90), "the page says the Mac has the address but no key")
            keep(app, "7-notices-on")
            let probe = app.webViews.buttons["Probar aviso"].firstMatch
            XCTAssertTrue(probe.waitForExistence(timeout: 30), "the page offers Probar aviso")
            XCTAssertTrue(scrollClearOfTabBar(app, probe), "Probar aviso is above the bottom tab bar before it is tapped")
            probe.tap()
            let sentence = app.webViews.staticTexts.containing(NSPredicate(format: "label BEGINSWITH %@",
                              "Falta la llave de avisos de Apple")).firstMatch
            let shown = sentence.waitForExistence(timeout: 60)
            keep(app, "7b-notice-test")
            let said = app.webViews.staticTexts.allElementsBoundByIndex.map { $0.label }.filter { $0.contains("aviso") }
            XCTAssertTrue(shown, "pressing Probar aviso shows the Mac's own missing-key sentence; the page said \(said)")
        }

        XCTContext.runActivity(named: "A Mac that does not answer shows «Tu Mac no contesta»") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestPort", "59999"]
            app.launch()
            XCTAssertTrue(matchFace(until: app.staticTexts["outage-title"], timeout: 120), "the outage screen shows")
            XCTAssertTrue(app.buttons["retry-button"].waitForExistence(timeout: 10), "the screen offers Reintentar")
            keep(app, "9-outage")
        }

        XCTContext.runActivity(named: "The largest text size clips nothing: the tab labels stay whole, the deck's buttons and the outage's Reintentar are reachable") { _ in
            let large = ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
            app.terminate()
            app.launchArguments = ["-HunterUITest"] + large
            app.launch()
            XCTAssertTrue(matchFace(until: week, timeout: 120), "the deck opens at the largest text size")
            XCTAssertTrue(card(app).waitForExistence(timeout: 60))
            for id in ["deck-discard", "deck-later"] {
                XCTAssertTrue(app.buttons[id].isHittable, "\(id) stays on screen and tappable")
            }
            let third = app.buttons["deck-apply"].exists ? app.buttons["deck-apply"] : app.buttons["deck-case"]
            XCTAssertTrue(third.isHittable, "the bar's filled button stays on screen and tappable")
            for id in tabs {
                XCTAssertEqual(app.buttons[id].frame.height, tabHeights[id] ?? 0, accuracy: 1,
                               "\(id)'s label stays whole on one line, so the tab is as tall as at the default size")
            }
            keep(app, "9b-deck-large-text")
            let why = app.buttons["deck-why"]
            let titleBefore = topTitle(app)
            for _ in 0..<4 where !why.isHittable { card(app).swipeUp() }
            XCTAssertTrue(why.isHittable, "the card scrolls inside itself, so its last link can be reached")
            XCTAssertEqual(topTitle(app), titleBefore, "a vertical drag at these sizes scrolls the card, never defers it")
            XCTAssertTrue(app.buttons["deck-discard"].isHittable, "the bar stays on screen while the card scrolls")
            keep(app, "9d-deck-large-text-scrolled")
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestPort", "59999"] + large
            app.launch()
            XCTAssertTrue(matchFace(until: app.staticTexts["outage-title"], timeout: 120))
            let retry = app.buttons["retry-button"]
            // At the largest text the outage's list runs past one screen, so scroll until Reintentar shows, as the deck's
            // card is scrolled above.
            for _ in 0..<6 where !retry.isHittable { app.swipeUp() }
            XCTAssertTrue(retry.isHittable, "Reintentar can be reached by scrolling")
            keep(app, "9c-outage-large-text")
        }

        XCTContext.runActivity(named: "Something on the Mac's address that cannot prove it is the Mac gets nothing") { _ in
            // The impostor (tests/ios_impostor.py) answers every request as if it were Hunter; the workflow then reads
            // its log: challenges only, never a key, a cookie, a body or a signed request.
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestPort", impostor]
            app.launch()
            XCTAssertTrue(matchFace(until: app.staticTexts["not-your-mac-title"], timeout: 120), "the app says it is not your Mac")
            XCTAssertTrue(app.buttons["retry-button"].exists, "the screen offers Reintentar")
            XCTAssertFalse(pages.exists, "no page of the impostor is shown")
            keep(app, "10-not-your-mac")
        }
    }

    private func card(_ app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: "deck-card").firstMatch
    }

    private func topTitle(_ app: XCUIApplication) -> String {
        card(app).staticTexts["deck-title"].firstMatch.label
    }

    /// The title of the top card once it is not `old`, or nil when it never changes.
    private func waitTitle(_ app: XCUIApplication, notEqualTo old: String, timeout: TimeInterval = 15) -> String? {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            let now = topTitle(app)
            if now != old && !now.isEmpty { return now }
            Thread.sleep(forTimeInterval: 0.3)
        }
        return nil
    }

    private func waitTitle(_ app: XCUIApplication, equalTo wanted: String, timeout: TimeInterval = 15) -> String? {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if topTitle(app) == wanted { return wanted }
            Thread.sleep(forTimeInterval: 0.3)
        }
        return nil
    }

    /// Taps the field and types once it holds the keyboard's focus. On the iOS 27.2 simulator the system's keyboard
    /// service was interrupted seconds after the address field took focus and dropped that focus before the app
    /// settled, which is when a tap returns, so a field without the focus by then is tapped again.
    private func enter(_ text: String, into id: String, in app: XCUIApplication) {
        let field = app.textFields[id]
        let focused = app.textFields.matching(NSPredicate(format: "identifier == %@ AND hasKeyboardFocus == true", id)).firstMatch
        for _ in 0..<3 where !focused.exists {
            field.tap()
        }
        field.typeText(text)
    }

    /// The app's own count of Face ID requests this launch (the test build draws it invisibly).
    private func asks(_ app: XCUIApplication) -> Int {
        Int(app.staticTexts["unlock-asks"].label) ?? -1
    }

    /// The app's own tab bar sits over the bottom of the page; a button that wraps below its top edge would be tapped
    /// through it, so scroll until the button's frame ends above the bar.
    private func scrollClearOfTabBar(_ app: XCUIApplication, _ element: XCUIElement) -> Bool {
        let bar = app.buttons["tab-decide"].firstMatch
        func clear() -> Bool { element.exists && bar.exists && element.frame.maxY < bar.frame.minY }
        for _ in 0..<6 {
            if clear() { return true }
            app.webViews.firstMatch.swipeUp()
        }
        return clear()
    }

    private func waitAsks(_ app: XCUIApplication, _ count: Int, timeout: TimeInterval) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if asks(app) == count { return true }
            Thread.sleep(forTimeInterval: 0.5)
        }
        return false
    }

    /// Posts the simulator's matching face once a second until `element` shows.
    private func matchFace(until element: XCUIElement, timeout: TimeInterval) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            Self.postMatchingFace()
            if element.waitForExistence(timeout: 1) { return true }
        }
        return false
    }

    /// The iOS SDK's Swift modules do not export notify.h, so notify_post is looked up in libSystem by name.
    private static func postMatchingFace() {
        typealias NotifyPost = @convention(c) (UnsafePointer<CChar>) -> UInt32
        guard let symbol = dlsym(UnsafeMutableRawPointer(bitPattern: -2), "notify_post") else { return }
        _ = unsafeBitCast(symbol, to: NotifyPost.self)("com.apple.BiometricKit_Sim.pearl.match")
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
