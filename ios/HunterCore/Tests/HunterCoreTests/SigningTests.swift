import XCTest
@testable import HunterCore

/// The phone and the Mac sign the same texts byte for byte. Fixtures/signing.json holds vectors computed with
/// openssl, apart from both implementations; tests/test_phone_keys.py checks tooling/phone_keys.py against the same
/// file, so a change on one side alone fails here or there.
final class SigningTests: XCTestCase {
    private struct Vectors: Decodable {
        struct Proof: Decodable {
            let key, purpose, device, nonce, server, text, signature: String
            let time: Int
        }

        struct Request: Decodable {
            let key, purpose, device, method, target, nonce, server, text, signature, header: String
            let time: Int
        }

        let proof: Proof
        let request: Request
    }

    private func vectors() throws -> Vectors {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "signing", withExtension: "json", subdirectory: "Fixtures"))
        return try JSONDecoder().decode(Vectors.self, from: Data(contentsOf: url))
    }

    func testTheMacsProofTextAndSignatureMatchTheVectors() throws {
        let v = try vectors().proof
        let purpose = try XCTUnwrap(Purpose(rawValue: v.purpose))
        let text = Signing.proofText(purpose: purpose, device: v.device, nonce: v.nonce, server: v.server, time: v.time)
        XCTAssertEqual(text, v.text)
        let key = try XCTUnwrap(Signing.data(base64url: v.key))
        XCTAssertEqual(key, Data(0x00...0x1f))
        XCTAssertEqual(Signing.sign(key: key, text: text), v.signature)
        XCTAssertTrue(Signing.matches(key: key, text: v.text, signature: v.signature))
    }

    func testARequestsTextSignatureAndHeaderMatchTheVectors() throws {
        let v = try vectors().request
        let purpose = try XCTUnwrap(Purpose(rawValue: v.purpose))
        XCTAssertEqual(purpose, .extensions)
        let text = Signing.requestText(purpose: purpose, device: v.device, method: v.method, target: v.target,
                                       time: v.time, nonce: v.nonce, server: v.server)
        XCTAssertEqual(text, v.text)
        let key = try XCTUnwrap(Signing.data(base64url: v.key))
        XCTAssertEqual(key, Data(0xa0...0xbf))
        XCTAssertEqual(Signing.sign(key: key, text: text), v.signature)
        XCTAssertEqual(Signing.header(device: v.device, time: v.time, nonce: v.nonce, server: v.server,
                                      signature: v.signature), v.header)
    }

    func testASignatureForAnotherTextKeyOrLengthDoesNotMatch() throws {
        let v = try vectors().proof
        let key = try XCTUnwrap(Signing.data(base64url: v.key))
        let other = try XCTUnwrap(Signing.data(base64url: try vectors().request.key))
        XCTAssertFalse(Signing.matches(key: key, text: v.text + "0", signature: v.signature))
        XCTAssertFalse(Signing.matches(key: other, text: v.text, signature: v.signature))
        XCTAssertFalse(Signing.matches(key: key, text: v.text, signature: String(v.signature.dropLast())))
        XCTAssertFalse(Signing.matches(key: key, text: v.text, signature: v.signature + "AA"))
        XCTAssertFalse(Signing.matches(key: key, text: v.text, signature: "not base64url!"))
        XCTAssertFalse(Signing.matches(key: key, text: v.text, signature: ""))
    }

    func testNoncesAreFreshAndInsideTheMacsShape() {
        let nonces = (0..<200).map { _ in Signing.nonce() }
        XCTAssertEqual(Set(nonces).count, nonces.count)
        for nonce in nonces {
            // tooling/phone_keys.py NONCE_RX
            XCTAssertNotNil(nonce.range(of: "^[A-Za-z0-9_-]{16,64}$", options: .regularExpression), nonce)
            XCTAssertEqual(nonce.count, 24)
        }
    }

    func testBase64urlHasNoPaddingAndRefusesOtherAlphabets() {
        XCTAssertEqual(Signing.base64url(Data([0xfb, 0xff])), "-_8")
        XCTAssertEqual(Signing.data(base64url: "-_8"), Data([0xfb, 0xff]))
        XCTAssertNil(Signing.data(base64url: "+/8="))
        XCTAssertNil(Signing.data(base64url: "a b"))
    }

    func testTheSignedTargetIsThePathAndQueryAsSentNeverTheHost() throws {
        let mac = Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")
        XCTAssertEqual(Signing.target(of: mac.share), "/api/extensiones/compartir")
        XCTAssertEqual(Signing.target(of: mac.session), "/api/sesion")
        XCTAssertEqual(Signing.target(of: mac.home), "/")
        let challenge = mac.challenge(device: "k3Yd_q-Z", nonce: "Wm9ub2NlLWZyb20tdGhlLXBob25l", purpose: .extensions)
        XCTAssertEqual(Signing.target(of: challenge),
                       "/api/reto?dispositivo=k3Yd_q-Z&nonce=Wm9ub2NlLWZyb20tdGhlLXBob25l&uso=extensiones")
        XCTAssertEqual(Signing.target(of: try XCTUnwrap(URL(string: "http://hunter-ci.test:9/a%20b?x=1%2B2"))), "/a%20b?x=1%2B2")
    }
}
