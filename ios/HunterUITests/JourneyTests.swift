import Darwin
import XCTest

/// The iPhone app against Hunter's real server on the CI runner, over a synthetic search (tests/ios_server.py):
/// pair with the Mac's typed code, open Decidir, send a waiting decision by leaving, then the away rules, the
/// share sheet of a download and the Mac-not-answering screen. One journey, because pairing is single-use and the
/// later steps need the paired phone.
///
/// Face ID is answered here, and only where the step expects its prompt. Whether it was asked is read from the
/// app's own request count, because the simulator answers a prompt faster than the lock screen can be seen.
final class JourneyTests: XCTestCase {
    func testPairThenLeaveAndComeBack() throws {
        let env = ProcessInfo.processInfo.environment
        let host = try XCTUnwrap(env["HUNTER_HOST"], "the CI step passes HUNTER_HOST")
        let code = try XCTUnwrap(env["HUNTER_CODE"], "the CI step passes HUNTER_CODE")
        let download = try XCTUnwrap(env["HUNTER_DOWNLOAD"], "the CI step passes HUNTER_DOWNLOAD")
        let app = XCUIApplication()
        app.launchArguments = ["-HunterUITest"]
        let pages = app.webViews.firstMatch

        XCTContext.runActivity(named: "Pair by code, pass Face ID, open Decidir") { _ in
            app.launch()
            let hostField = app.textFields["host-field"]
            XCTAssertTrue(hostField.waitForExistence(timeout: 30), "the pairing screen shows first")
            hostField.tap()
            hostField.typeText(host)
            let codeField = app.textFields["code-field"]
            codeField.tap()
            codeField.typeText(code)
            keep(app, "1-pairing")
            app.buttons["pair-button"].tap()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30), "reading the credential back asks Face ID")
            XCTAssertTrue(matchFace(until: pages, timeout: 90), "Decidir opens after Face ID")
            XCTAssertTrue(app.webViews.staticTexts["Por decidir"].firstMatch.waitForExistence(timeout: 60),
                          "the home's first lane is Decidir's deck")
            keep(app, "2-decidir")
        }

        XCTContext.runActivity(named: "Leaving sends the deck's waiting decision") { _ in
            let discard = app.webViews.buttons["Descartar"].firstMatch
            XCTAssertTrue(discard.waitForExistence(timeout: 30), "the top card has its Descartar button")
            discard.tap()
            // The deck sends a decision after 8 s. Leaving the app calls hunterBeforeQuit at once; ending the app
            // 3 s later leaves no time for the page's timer or a reload, so only hunterBeforeQuit can have sent it
            // (the workflow compares the Mac's decisions with what they were before the journey).
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 3)
            app.terminate()
        }

        XCTContext.runActivity(named: "A new start asks Face ID; a short trip does not") { _ in
            app.launch()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30), "opening the app asks Face ID")
            XCTAssertTrue(matchFace(until: pages, timeout: 90))
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 15)
            app.activate()
            XCTAssertTrue(pages.waitForExistence(timeout: 15), "back inside five minutes shows the pages")
            Thread.sleep(forTimeInterval: 5)
            XCTAssertEqual(asks(app), 1, "no Face ID after a short trip")
            keep(app, "3-short-trip")
        }

        XCTContext.runActivity(named: "Five minutes away asks Face ID again") { _ in
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 305)
            app.activate()
            XCTAssertTrue(waitAsks(app, 2, timeout: 20), "coming back after five minutes asks Face ID again")
            keep(app, "4-locked")
            XCTAssertTrue(matchFace(until: pages, timeout: 90), "Face ID opens the pages again")
        }

        XCTContext.runActivity(named: "A download opens the share sheet, and leaving closes it") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestStartPath", download]
            app.launch()
            XCTAssertTrue(waitAsks(app, 1, timeout: 30))
            XCTAssertTrue(matchFace(until: pages, timeout: 90))
            let sheet = app.otherElements["ActivityListView"]
            XCTAssertTrue(sheet.waitForExistence(timeout: 60), "the CV goes to the share sheet")
            keep(app, "5-share-sheet")
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 3)
            app.activate()
            // Looked at once, right after returning: the test's start address is the download itself, so WebKit may
            // restart that load a few seconds later and present a new sheet, which is not this one outliving the trip.
            XCTAssertFalse(sheet.exists, "the sheet does not outlive leaving the app")
        }

        XCTContext.runActivity(named: "A Mac that does not answer shows «Tu Mac no contesta»") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestPort", "59999"]
            app.launch()
            XCTAssertTrue(matchFace(until: app.staticTexts["outage-title"], timeout: 120), "the outage screen shows")
            XCTAssertTrue(app.buttons["retry-button"].waitForExistence(timeout: 10), "the screen offers Reintentar")
            keep(app, "6-outage")
        }
    }

    /// The app's own count of Face ID requests this launch (the test build draws it invisibly).
    private func asks(_ app: XCUIApplication) -> Int {
        Int(app.staticTexts["unlock-asks"].label) ?? -1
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
