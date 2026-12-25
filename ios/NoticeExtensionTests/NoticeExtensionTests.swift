import HunterCore
import UserNotifications
import XCTest

/// Calls the notification extension's `didReceive` the way the system does, against the Mac the journey paired
/// (tests/ios_server.py). `xcrun simctl push` does not launch app extensions, so this is the simulator's proof that the
/// extension replaces the placeholder with the lock-screen text of today's sentence (its safe pieces and the way in, never
/// a company's name) and leaves it when the Mac does not answer; the system's own call into the extension is left to a
/// real iPhone.
final class NoticeExtensionTests: XCTestCase {
    private let placeholder = "Hunter tiene algo para ti"

    private func deliver() throws -> String {
        let content = UNMutableNotificationContent()
        content.title = "Hunter"
        content.body = placeholder
        let request = UNNotificationRequest(identifier: "ci", content: content, trigger: nil)
        let done = expectation(description: "the extension hands back the notice")
        var body = ""
        NotificationService().didReceive(request) { delivered in
            body = delivered.body
            done.fulfill()
        }
        wait(for: [done], timeout: 40)
        return body
    }

    func testTheMacsSentenceReplacesThePlaceholderWithoutTheCompany() throws {
        let notice = try XCTUnwrap(ProcessInfo.processInfo.environment["HUNTER_NOTICE"], "what the locked phone shows")
        XCTAssertNotNil(SharedStore.endpoint, "the journey paired this simulator, so the group holds the Mac's address")
        XCTAssertEqual(try deliver(), notice)
    }

    func testThePlaceholderStaysWhenTheMacDoesNotAnswer() throws {
        let paired = try XCTUnwrap(SharedStore.endpoint)
        SharedStore.endpoint = Endpoint(host: paired.host, secure: paired.secure, port: 59999)
        defer { SharedStore.endpoint = paired }
        XCTAssertEqual(try deliver(), placeholder)
    }
}
