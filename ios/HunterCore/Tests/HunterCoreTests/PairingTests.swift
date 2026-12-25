import XCTest
@testable import HunterCore

/// The app pairs from the QR of Ajustes → Teléfono or from the single-use code typed with the Mac's name.
/// The accepted names and the code's shape mirror tooling/phone.py `valid_host` and PAIR_CODE_DIGITS.
final class PairingTests: XCTestCase {
    let token = "Zk3_x-abcdefghijklmnopqrstuvwxyz0123"

    func testTheMacsQRGivesItsHostAndToken() throws {
        let input = try Pairing.parseQR("https://mac-ejemplo.colas-alfa.ts.net/emparejar?t=\(token)")
        XCTAssertEqual(input, .qr(host: "mac-ejemplo.colas-alfa.ts.net", token: token))
    }

    func testAQRThatIsNotHuntersPairingLinkIsRefused() {
        let bad = [
            "http://mac-ejemplo.colas-alfa.ts.net/emparejar?t=\(token)",            // not https
            "https://mac-ejemplo.colas-alfa.ts.net/entrar?t=\(token)",              // another route
            "https://mac-ejemplo.colas-alfa.ts.net:8443/emparejar?t=\(token)",      // a port
            "https://user@mac-ejemplo.colas-alfa.ts.net/emparejar?t=\(token)",      // userinfo
            "https://colas-alfa.ts.net/emparejar?t=\(token)",                       // the network's name alone
            "https://mac-ejemplo.colas-alfa.ts.net/emparejar?t=short",              // a token too short
            "https://mac-ejemplo.colas-alfa.ts.net/emparejar",                      // no token
            "WIFI:S:home;T:WPA;P:secret;;", "not a url",
        ]
        for payload in bad {
            XCTAssertThrowsError(try Pairing.parseQR(payload), payload)
        }
    }

    func testTheTypedCodeKeepsOnlyItsEightDigits() throws {
        XCTAssertEqual(try Pairing.code(host: " Mac-Ejemplo.Colas-Alfa.TS.net. ", typed: "4471 9032"),
                       .code(host: "mac-ejemplo.colas-alfa.ts.net", digits: "44719032"))
        XCTAssertEqual(try Pairing.code(host: "mac-ejemplo.colas-alfa.ts.net", typed: "4471-9032"),
                       .code(host: "mac-ejemplo.colas-alfa.ts.net", digits: "44719032"))
    }

    func testACodeThatIsNotEightDigitsIsRefused() {
        for typed in ["", "1234567", "123456789", "1234 56ab", "１２３４５６７８"] {
            XCTAssertThrowsError(try Pairing.code(host: "mac-ejemplo.colas-alfa.ts.net", typed: typed), typed)
        }
    }

    func testHostsFollowThePythonRule() throws {
        XCTAssertEqual(try Pairing.validHost("mac-ejemplo.tail0a1b2c.ts.net"), "mac-ejemplo.tail0a1b2c.ts.net")
        for bad in ["", "sin-puntos", "https://mac.ts.net", "mac.ts.net:443", "user@mac.ts.net", "mac.ts.net/extra",
                    "a..ts.net", "-mac.ts.net", "mac.-ts.net", "colas-alfa.ts.net"] {
            XCTAssertThrowsError(try Pairing.validHost(bad), bad)
        }
    }

    func testTheRequestBodyCarriesExactlyTheTokenOrTheCode() throws {
        let qr = try PairingRequest(.qr(host: "h.a.ts.net", token: token)).body()
        XCTAssertEqual(String(data: qr, encoding: .utf8), "{\"t\":\"\(token)\"}")
        let code = try PairingRequest(.code(host: "h.a.ts.net", digits: "44719032")).body()
        XCTAssertEqual(String(data: code, encoding: .utf8), "{\"codigo\":\"44719032\"}")
    }

    func testTheMacsAnswerDecodesAsTheServerWritesIt() throws {
        // Shape taken from tests/test_phone_app.py's pairing answer (tooling/phone_ui.py pair_app).
        let json = #"{"dispositivo": "k3Yd_q-Z", "llave_app": "a-key", "llave_extensiones": "e-key"}"#
        let got = try JSONDecoder().decode(PairingResponse.self, from: Data(json.utf8))
        XCTAssertEqual(got.appKey, DeviceKey(device: "k3Yd_q-Z", key: "a-key"))
        XCTAssertEqual(got.extensionsKey, DeviceKey(device: "k3Yd_q-Z", key: "e-key"))
        // The earlier version's answer, a fixed credential, is not a pairing.
        let earlier = #"{"credencial": "c", "extensiones": "e", "cookie": "busqueda_dispositivo_18094", "segundos": 7776000}"#
        XCTAssertThrowsError(try JSONDecoder().decode(PairingResponse.self, from: Data(earlier.utf8)))
        let err = try JSONDecoder().decode(ServerError.self, from: Data(#"{"error": "Ese código no coincide."}"#.utf8))
        XCTAssertEqual(err.error, "Ese código no coincide.")
    }

    func testOnlyAMacOutsideTsNetIsAskedAboutBeforePairing() throws {
        XCTAssertFalse(Pairing.needsConfirmation(try Pairing.code(host: "mac-ejemplo.colas-alfa.ts.net", typed: "44719032")))
        XCTAssertFalse(Pairing.needsConfirmation(try Pairing.parseQR("https://mac-ejemplo.colas-alfa.ts.net/emparejar?t=\(token)")))
        for host in ["hunter-ci.test", "mac.example.com", "mac-ejemplo.colas-alfa.ts.net.example.com", "ts.net.example"] {
            XCTAssertTrue(Pairing.needsConfirmation(try Pairing.code(host: host, typed: "44719032")), host)
        }
        XCTAssertTrue(Pairing.needsConfirmation(try Pairing.parseQR("https://mac.example.com/emparejar?t=\(token)")))
    }
}
