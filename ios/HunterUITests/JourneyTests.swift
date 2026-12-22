import XCTest

/// The iPhone app against Hunter's real server on the CI runner, over a synthetic search (tests/ios_server.py):
/// pair with the Mac's typed code, pass the simulated Face ID, see Decidir's lane, then leave and come back.
/// One journey, because pairing is single-use and the later steps need the paired phone.
final class JourneyTests: XCTestCase {
    func testPairThenLeaveAndComeBack() throws {
        let env = ProcessInfo.processInfo.environment
        let host = try XCTUnwrap(env["HUNTER_HOST"], "the CI step passes HUNTER_HOST")
        let code = try XCTUnwrap(env["HUNTER_CODE"], "the CI step passes HUNTER_CODE")
        let app = XCUIApplication()
        app.launchArguments = ["-HunterUITest"]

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
            // Reading the credential back asks Face ID; the workflow answers it with the simulator's matching face.
            XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 90), "Decidir opens after Face ID")
            XCTAssertTrue(app.webViews.staticTexts["Por decidir"].firstMatch.waitForExistence(timeout: 60),
                          "the home's first lane is Decidir's deck")
            keep(app, "2-decidir")
        }

        XCTContext.runActivity(named: "Waiting decisions go out when the app leaves; a short trip needs no Face ID") { _ in
            let discard = app.webViews.buttons["Descartar"].firstMatch
            XCTAssertTrue(discard.waitForExistence(timeout: 30), "the top card has its Descartar button")
            discard.tap()
            // The deck holds a decision for 8 s; leaving sends it at once (the workflow compares the Mac's
            // decisions with what they were before the journey).
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 12)
            app.activate()
            XCTAssertTrue(app.webViews.firstMatch.waitForExistence(timeout: 15), "back inside five minutes shows the pages")
            XCTAssertFalse(app.otherElements["lock-screen"].exists, "no Face ID screen after a short trip")
            keep(app, "3-short-trip")
        }

        XCTContext.runActivity(named: "Five minutes away asks Face ID again") { _ in
            XCUIDevice.shared.press(.home)
            Thread.sleep(forTimeInterval: 305)
            app.activate()
            XCTAssertTrue(app.otherElements["lock-screen"].waitForExistence(timeout: 20), "the lock screen shows first")
            keep(app, "4-locked")
            XCTAssertTrue(app.webViews.staticTexts["Por decidir"].firstMatch.waitForExistence(timeout: 60),
                          "Face ID opens the pages again")
        }

        XCTContext.runActivity(named: "A Mac that does not answer shows «Tu Mac no contesta»") { _ in
            app.terminate()
            app.launchArguments = ["-HunterUITest", "-HunterUITestPort", "9"]
            app.launch()
            XCTAssertTrue(app.staticTexts["outage-title"].waitForExistence(timeout: 120), "the outage screen shows")
            XCTAssertTrue(app.buttons["retry-button"].exists)
            keep(app, "5-outage")
        }
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
