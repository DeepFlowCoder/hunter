import XCTest
import CryptoKit
@testable import HunterCore

/// Whatever answers on the Mac's address gets nothing it can use unless it proves it holds the device's key: another
/// account of the same Mac listening on Hunter's port while Hunter is off sees one challenge, never a key, a cookie or
/// a signed request. The Mac's side here is a stand-in written apart from Signing, after tooling/phone_keys.py.
final class MacLinkTests: XCTestCase {
    private let mac = Endpoint(host: "mac-ejemplo.colas-alfa.ts.net")
    // Fixtures/signing.json's request key (bytes a0..bf).
    private let key = DeviceKey(device: "k3Yd_q-Z", key: "oKGio6SlpqeoqaqrrK2ur7CxsrO0tba3uLm6u7y9vr8")
    private let item = SharedItem(url: "https://careers.example/jobs/1", text: "Backend Engineer en Nuevo Co")
    /// The phone's clock in these tests; the stand-in Mac's runs an hour ahead.
    private let phoneNow = Date(timeIntervalSince1970: 1_798_156_400)

    /// Records every request the phone sends and answers it.
    private final class Wire {
        var sent: [URLRequest] = []
        private let answer: (URLRequest) throws -> (Int, Data)

        init(_ answer: @escaping (URLRequest) throws -> (Int, Data)) { self.answer = answer }

        func transport(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
            sent.append(request)
            let (status, data) = try answer(request)
            return (data, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: [:])!)
        }

        var paths: [String] { sent.map { $0.url!.path } }
    }

    /// The Mac's side: its own canonical texts and its own HMAC, a clock, a server run and the nonces it has seen.
    private final class StandInMac {
        let keyBytes = Data((0xa0...0xbf).map { UInt8($0) })
        let device = "k3Yd_q-Z"
        var server = "c2VydmVyLXJ1bi0xMjM0NTY3"
        var clock = 1_798_160_000
        var seen: Set<String> = []
        var answers: [String: (Int, String)] = [
            "/api/extensiones/compartir": (200, #"{"ok":true,"mensaje":"Lista en Decidir."}"#),
            "/api/extensiones/frase": (200, #"{"frase":"Va bien · 2 decisiones","hecha":null}"#),
            "/api/sesion": (200, #"{"cookie":"busqueda_18094","sesion":"s-123"}"#),
        ]
        /// Called after each challenge it answers; a test uses it to restart the Mac in between.
        var afterChallenge: () -> Void = {}

        func hmac(_ text: String) -> String {
            let code = HMAC<SHA256>.authenticationCode(for: Data(text.utf8), using: SymmetricKey(data: keyBytes))
            return Data(code).base64EncodedString().replacingOccurrences(of: "+", with: "-")
                .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
        }

        func answer(_ request: URLRequest) -> (Int, Data) {
            let parts = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!
            if parts.path == "/api/reto" {
                var q: [String: String] = [:]
                for item in parts.queryItems ?? [] { q[item.name] = item.value }
                guard q["dispositivo"] == device, let nonce = q["nonce"], let purpose = q["uso"] else { return (401, Data()) }
                let firma = hmac("hunter-mac-v1\n\(purpose)\n\(device)\n\(nonce)\n\(server)\n\(clock)")
                defer { afterChallenge() }
                return (200, Data(#"{"servidor":"\#(server)","hora":\#(clock),"firma":"\#(firma)"}"#.utf8))
            }
            var fields: [String: String] = [:]
            let header = request.value(forHTTPHeaderField: "Authorization") ?? ""
            guard header.hasPrefix("Hunter ") else { return (401, Data()) }
            for pair in header.dropFirst("Hunter ".count).components(separatedBy: ", ") {
                let kv = pair.split(separator: "=", maxSplits: 1).map(String.init)
                if kv.count == 2 { fields[kv[0]] = kv[1] }
            }
            let purpose = parts.path.hasPrefix("/api/extensiones/") ? "extensiones" : "app"
            guard fields["dispositivo"] == device, let at = fields["hora"].flatMap(Int.init), let nonce = fields["nonce"],
                  fields["servidor"] == server, abs(at - clock) <= 300,
                  fields["firma"] == hmac("hunter-request-v1\n\(purpose)\n\(device)\n\(request.httpMethod!)\n\(parts.path)\n\(at)\n\(nonce)\n\(server)"),
                  seen.insert(nonce).inserted
            else { return (403, Data(#"{"error":"Petición vencida o repetida."}"#.utf8)) }
            let (status, body) = answers[parts.path] ?? (404, "{}")
            return (status, Data(body.utf8))
        }
    }

    private func link(_ wire: Wire, key: DeviceKey? = nil, purpose: Purpose = .extensions) -> MacLink {
        MacLink(endpoint: mac, key: key ?? self.key, purpose: purpose, transport: wire.transport, now: { self.phoneNow })
    }

    private func share() throws -> URLRequest { try ShareRequest.make(endpoint: mac, item: item) }

    // MARK: what does not prove it is the Mac

    func testAnImpostorThatCannotProveItIsTheMacGetsOnlyOneChallenge() async throws {
        let real = StandInMac()
        // A proof the real Mac gave for another challenge, replayed: it is bound to that challenge's nonce.
        let earlier = real.answer(URLRequest(url: mac.challenge(device: key.device, nonce: "QW5vdGhlck5vbmNlMDAwMDAw", purpose: .extensions))).1
        let impostors: [String: Data] = [
            "made-up signature": Data(#"{"servidor":"c2VydmVyLXJ1bi0xMjM0NTY3","hora":1798160000,"firma":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}"#.utf8),
            "a real proof for another nonce": earlier,
            "a page": Data("<!doctype html><title>Hunter</title>".utf8),
            "empty": Data(),
        ]
        for (name, body) in impostors {
            let wire = Wire { _ in (200, body) }
            guard case .refused(.notYourMac) = await link(wire).send(try share()) else { return XCTFail(name) }
            XCTAssertEqual(wire.sent.count, 1, name)
            let only = try XCTUnwrap(wire.sent.first)
            XCTAssertEqual(only.httpMethod, "GET", name)
            XCTAssertEqual(only.url?.path, "/api/reto", name)
            XCTAssertNil(only.value(forHTTPHeaderField: "Authorization"), name)
            XCTAssertNil(only.value(forHTTPHeaderField: "Cookie"), name)
            XCTAssertNil(only.httpBody, name)
            XCTAssertFalse(only.url!.absoluteString.contains(key.key), name)
        }
    }

    func testWhatTheAddressAnswersInsteadOfAProofDecidesTheRefusalAndNothingElseIsSent() async throws {
        let cases: [(Int?, MacRefusal)] = [(401, .unpaired), (403, .unpaired), (502, .outage), (503, .outage), (504, .outage),
                                           (500, .notYourMac), (404, .notYourMac), (nil, .outage)]
        for (status, wanted) in cases {
            let wire = Wire { _ in
                guard let status else { throw URLError(.cannotConnectToHost) }
                return (status, Data(#"{"error":"x"}"#.utf8))
            }
            let reply = await link(wire).send(try share())
            guard case .refused(let got) = reply else { return XCTFail("\(String(describing: status)): \(reply)") }
            XCTAssertEqual(got, wanted, "\(String(describing: status))")
            XCTAssertEqual(wire.paths, ["/api/reto"], "\(String(describing: status))")
        }
    }

    func testAKeyThatIsNotBase64urlSendsNothing() async throws {
        let wire = Wire { _ in (200, Data()) }
        guard case .refused(.unpaired) = await link(wire, key: DeviceKey(device: "k3Yd_q-Z", key: "not a key!")).send(try share())
        else { return XCTFail() }
        XCTAssertTrue(wire.sent.isEmpty)
    }

    // MARK: the Mac

    func testOnceTheMacProvesItselfOneRequestGoesSignedWithTheMacsClock() async throws {
        let stand = StandInMac()
        let wire = Wire(stand.answer)
        guard case .answered(200, let data) = await link(wire).send(try share()) else { return XCTFail() }
        XCTAssertEqual(String(data: data, encoding: .utf8), #"{"ok":true,"mensaje":"Lista en Decidir."}"#)
        XCTAssertEqual(wire.paths, ["/api/reto", "/api/extensiones/compartir"])
        let signed = wire.sent[1]
        let header = try XCTUnwrap(signed.value(forHTTPHeaderField: "Authorization"))
        // The phone's clock is an hour behind the Mac's; the request carries the Mac's time from the proof.
        XCTAssertTrue(header.hasPrefix("Hunter dispositivo=k3Yd_q-Z, hora=1798160000, nonce="), header)
        XCTAssertNil(signed.value(forHTTPHeaderField: "Cookie"))
        XCTAssertFalse(header.contains(key.key))
        let body = try JSONDecoder().decode([String: String].self, from: try XCTUnwrap(signed.httpBody))
        XCTAssertEqual(body, ["url": "https://careers.example/jobs/1", "text": "Backend Engineer en Nuevo Co"])
    }

    func testAMacThatRestartedBetweenProofAndRequestGetsOneNewChallengeAndOneMoreTry() async throws {
        let stand = StandInMac()
        var challenges = 0
        stand.afterChallenge = {
            challenges += 1
            if challenges == 1 { stand.server = "bmV3LXNlcnZlci1ydW4tOTk5OTk5" }
        }
        let wire = Wire(stand.answer)
        guard case .answered(200, _) = await link(wire).send(try share()) else { return XCTFail() }
        XCTAssertEqual(wire.paths, ["/api/reto", "/api/extensiones/compartir", "/api/reto", "/api/extensiones/compartir"])
        let headers = [wire.sent[1], wire.sent[3]].compactMap { $0.value(forHTTPHeaderField: "Authorization") }
        XCTAssertEqual(Set(headers).count, 2, "each try carries its own nonce and server run")
        XCTAssertTrue(headers[1].contains("servidor=bmV3LXNlcnZlci1ydW4tOTk5OTk5"))
    }

    func testAMacThatRefusesTheSignatureTwiceGetsNoThirdTry() async throws {
        let stand = StandInMac()
        stand.clock += 10_000  // proofs carry a time the stand-in's own window then refuses
        let wire = Wire { request in
            request.url?.path == "/api/reto" ? stand.answer(request) : (403, Data(#"{"error":"Petición vencida o repetida."}"#.utf8))
        }
        guard case .answered(403, _) = await link(wire).send(try share()) else { return XCTFail() }
        XCTAssertEqual(wire.paths.count, 4)
    }

    func testARequestThatGetsNoAnswerAfterTheProofIsLost() async throws {
        let stand = StandInMac()
        let wire = Wire { request in
            if request.url?.path == "/api/reto" { return stand.answer(request) }
            throw URLError(.timedOut)
        }
        guard case .lost(let error) = await link(wire).send(try share()) else { return XCTFail() }
        XCTAssertEqual(ShareOutcome.interpret(error), .slow)
    }

    // MARK: what the callers make of it

    func testTheAppKeyOpensASessionOnlyFromTheMac() async throws {
        let stand = StandInMac()
        let opened = await link(Wire(stand.answer), purpose: .app).openSession()
        XCTAssertEqual(opened, .opened(MacSession(name: "busqueda_18094", value: "s-123")))
        let impostor = await link(Wire { _ in (200, Data(#"{"cookie":"busqueda_18094","sesion":"stolen"}"#.utf8)) },
                                  purpose: .app).openSession()
        XCTAssertEqual(impostor, .refused(.notYourMac))
        stand.answers["/api/sesion"] = (401, #"{"error":"Esta app ya no está emparejada con tu Mac."}"#)
        let unlinked = await link(Wire(stand.answer), purpose: .app).openSession()
        XCTAssertEqual(unlinked, .refused(.unpaired))
    }

    func testTheWidgetsSentenceAndTheShareSheetSayWhatHappened() async throws {
        let stand = StandInMac()
        let fetched = await SentenceClient.load(endpoint: mac, key: key, now: phoneNow, transport: Wire(stand.answer).transport)
        XCTAssertEqual(fetched, .answered(DailySentence(frase: "Va bien · 2 decisiones", hecha: nil), at: phoneNow))
        let impostor = Wire { _ in (200, Data("{}".utf8)) }
        // Something that is not the Mac is no unpairing: the widget keeps its last sentence.
        let fromImpostor = await SentenceClient.load(endpoint: mac, key: key, transport: impostor.transport)
        XCTAssertEqual(fromImpostor, .silent)
        let unlinked = await SentenceClient.load(endpoint: mac, key: key, transport: Wire { _ in (401, Data()) }.transport)
        XCTAssertEqual(unlinked, .unpaired)
        let shared = await ShareRequest.send(item, endpoint: mac, key: key, transport: Wire(stand.answer).transport)
        XCTAssertEqual(shared, ShareOutcome(saved: true, sentence: "Lista en Decidir."))
        let sharedWithImpostor = await ShareRequest.send(item, endpoint: mac, key: key, transport: impostor.transport)
        XCTAssertEqual(sharedWithImpostor, .notYourMac)
        XCTAssertEqual(impostor.paths, ["/api/reto", "/api/reto"])
    }
}
