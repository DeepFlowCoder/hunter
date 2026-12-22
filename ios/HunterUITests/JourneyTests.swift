import XCTest

/// The iPhone app against Hunter's real server on the CI runner, over a synthetic search (tests/ios_server.py):
/// pair with the Mac's typed code, pass the simulated Face ID, and see Decidir's lane.
/// Source: the brief, "one XCUITest journey ... (pair, simulated Face ID, open Decidir)".
final class JourneyTests: XCTestCase {
    func testPairThenOpenDecidir() throws {
        let env = ProcessInfo.processInfo.environment
        let host = try XCTUnwrap(env["HUNTER_HOST"], "the CI step passes HUNTER_HOST")
        let code = try XCTUnwrap(env["HUNTER_CODE"], "the CI step passes HUNTER_CODE")

        let app = XCUIApplication()
        app.launchArguments = ["-HunterUITest"]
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
        let web = app.webViews.firstMatch
        XCTAssertTrue(web.waitForExistence(timeout: 90), "Decidir opens after Face ID")
        let lane = web.staticTexts["Por decidir"].firstMatch
        XCTAssertTrue(lane.waitForExistence(timeout: 60), "the home's first lane is Decidir's deck")
        keep(app, "2-decidir")
    }

    private func keep(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: app.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
