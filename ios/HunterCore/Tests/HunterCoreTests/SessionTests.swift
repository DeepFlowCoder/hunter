import XCTest
@testable import HunterCore

/// Face ID is asked when the app opens and after five minutes away;
/// the «Tu Mac no contesta» triggers, the https tailnet host with the device cookie, and the daily sentence route.
final class SessionTests: XCTestCase {
    let t0 = Date(timeIntervalSince1970: 1_800_000_000)

    func testFiveMinutesAwayAsksAndAShorterAbsenceReloads() {
        XCTAssertEqual(AwayClock.onReturn(leftAt: t0, now: t0.addingTimeInterval(299)), .reload)
        XCTAssertEqual(AwayClock.onReturn(leftAt: t0, now: t0.addingTimeInterval(300)), .unlock)
        XCTAssertEqual(AwayClock.onReturn(leftAt: t0, now: t0.addingTimeInterval(3600)), .unlock)
    }

    func testBecomingActiveWithoutHavingLeftDoesNothing() {
        // Control Center, a call or the Face ID sheet closing make the app inactive, never in the background.
        XCTAssertEqual(AwayClock.onReturn(leftAt: nil, now: t0), .nothing)
    }

    func testAClockMovedBackAsksAgain() {
        XCTAssertEqual(AwayClock.onReturn(leftAt: t0, now: t0.addingTimeInterval(-10)), .unlock)
    }

    func testGatewayStatusesAndUnreachableErrorsAreOutages() {
        for status in [502, 503, 504] { XCTAssertTrue(MacOutage.isOutage(status: status), "\(status)") }
        for status in [200, 302, 401, 403, 404, 500] { XCTAssertFalse(MacOutage.isOutage(status: status), "\(status)") }
        for code in [NSURLErrorTimedOut, NSURLErrorCannotConnectToHost, NSURLErrorNotConnectedToInternet,
                     NSURLErrorCannotFindHost, NSURLErrorDNSLookupFailed, NSURLErrorNetworkConnectionLost] {
            XCTAssertTrue(MacOutage.isOutage(NSError(domain: NSURLErrorDomain, code: code)), "\(code)")
        }
        XCTAssertFalse(MacOutage.isOutage(NSError(domain: NSURLErrorDomain, code: NSURLErrorCancelled)))
        XCTAssertFalse(MacOutage.isOutage(NSError(domain: "other", code: NSURLErrorTimedOut)))
    }

    func testAFailedLoadShowsTheOutageScreenUnlessTheAppCancelledIt() {
        XCTAssertTrue(MacOutage.failsTheLoad(NSError(domain: NSURLErrorDomain, code: NSURLErrorCannotConnectToHost)))
        XCTAssertTrue(MacOutage.failsTheLoad(NSError(domain: NSURLErrorDomain, code: NSURLErrorSecureConnectionFailed)))
        XCTAssertTrue(MacOutage.failsTheLoad(NSError(domain: "other", code: 1)))
        XCTAssertFalse(MacOutage.failsTheLoad(NSError(domain: NSURLErrorDomain, code: NSURLErrorCancelled)))
        XCTAssertFalse(MacOutage.failsTheLoad(NSError(domain: "WebKitErrorDomain", code: 102)))
    }

    func testEndpointIsHTTPSOnTheTailnetHostAndHTTPOnlyWhenTheTestBuildAsks() {
        let e = Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")
        XCTAssertEqual(e.home.absoluteString, "https://mac-ejemplo.colas-alfa.ts.net/")
        XCTAssertEqual(e.pairing.absoluteString, "https://mac-ejemplo.colas-alfa.ts.net/api/emparejar")
        XCTAssertEqual(e.sentence.absoluteString, "https://mac-ejemplo.colas-alfa.ts.net/api/extensiones/frase")
        XCTAssertEqual(Endpoint(host: "hunter-ci.test", secure: false).home.absoluteString, "http://hunter-ci.test/")
        XCTAssertEqual(Endpoint(host: "hunter-ci.test", secure: false, port: 9).home.absoluteString, "http://hunter-ci.test:9/")
    }

    func testTheDeviceCookieIsSecureHTTPOnlyStrictAndForTheHostAlone() throws {
        let cookie = try XCTUnwrap(Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")
            .deviceCookie(name: "busqueda_dispositivo_18094", value: "cred", seconds: 90 * 86400, now: t0))
        XCTAssertEqual(cookie.name, "busqueda_dispositivo_18094")
        XCTAssertEqual(cookie.value, "cred")
        XCTAssertEqual(cookie.domain, "mac-ejemplo.colas-alfa.ts.net")
        XCTAssertTrue(cookie.isSecure)
        XCTAssertTrue(cookie.isHTTPOnly)
        XCTAssertEqual(cookie.sameSitePolicy, .sameSiteStrict)
        XCTAssertEqual(cookie.expiresDate, t0.addingTimeInterval(90 * 86400))
        let test = try XCTUnwrap(Endpoint(host: "hunter-ci.test", secure: false).deviceCookie(name: "n", value: "v", seconds: 60))
        XCTAssertFalse(test.isSecure)  // an http page never receives a Secure cookie
    }

    func testTheDailySentenceDecodesWithItsTimeOrAsNulls() throws {
        // Shapes taken from tests/test_phone_app.py's answers of /api/extensiones/frase.
        let made = #"{"frase": "Va bien · 2 decisiones", "hecha": "2026-12-22T06:41:00-06:00"}"#
        let got = try JSONDecoder().decode(DailySentence.self, from: Data(made.utf8))
        XCTAssertEqual(got.frase, "Va bien · 2 decisiones")
        XCTAssertEqual(got.hecha, Date(timeIntervalSince1970: 1_797_943_260))  // 2026-12-22 12:41:00 UTC
        let none = try JSONDecoder().decode(DailySentence.self, from: Data(#"{"frase": null, "hecha": null}"#.utf8))
        XCTAssertEqual(none, DailySentence(frase: nil, hecha: nil))
    }
}
