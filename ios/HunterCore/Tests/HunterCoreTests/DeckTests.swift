import XCTest
@testable import HunterCore

/// Por decidir in the app: the Mac's JSON as the deck reads it, the 8-second wait with Deshacer, the ordered `lote`
/// each batch goes as, and what a refusal does. The fixture is the answer of `/telefono/decidir.json` over the
/// synthetic search (tooling/deck_ui.py; tests/test_deck_phone.py keeps its fields in step with the route).
final class DeckTests: XCTestCase {
    let t0 = Date(timeIntervalSince1970: 1_800_000_000)

    func page() throws -> DeckPage {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "deck", withExtension: "json", subdirectory: "Fixtures"))
        return try DeckPage.decode(Data(contentsOf: url))
    }

    func queue() throws -> DeckQueue {
        let p = try page()
        return DeckQueue(cards: p.roles, wait: TimeInterval(p.waitMs) / 1000)
    }

    func testTheMacsJSONDecodesWithItsOrderAndFields() throws {
        let p = try page()
        XCTAssertEqual(p.waitMs, 8000)
        XCTAssertEqual(p.roles.count, 3)
        let first = p.roles[0]
        XCTAssertEqual(first.ref, "36ad3be45ca31ec0")
        XCTAssertEqual(first.verdict, "APPLY")
        XCTAssertEqual(first.verdictLabel, "Postular")
        XCTAssertEqual(first.score, 76)
        XCTAssertEqual(first.thresholds, DeckRole.Thresholds(consider: 60, apply: 75))
        XCTAssertTrue(first.canApply)
        XCTAssertEqual(first.criteria.rows.first?.pointsText, "25")
        XCTAssertFalse(p.week.isEmpty)
        // A role below the apply threshold never offers Postular by swipe, and says why in the Mac's words.
        let below = p.roles[2]
        XCTAssertEqual(below.verdict, "CONSIDER")
        XCTAssertFalse(below.canApply)
        XCTAssertFalse(below.gate.isEmpty)
    }

    // Intent: the iPhone deck draws a posting that may be closed in the web's warning colours, as the web deck does.
    func testTheChipsTheMacMarksAsWarningsAreTheOnesTheCardDrawsAsWarnings() throws {
        let p = try page()
        let first = p.roles[0]
        XCTAssertEqual(first.chips, ["Bolsa oficial", "Puede estar cerrada: publicada hace 40 días",
                                     "Conoces a 2 · Person58 Synth58 (Account Executive)"])
        XCTAssertEqual(first.chips.map(first.warns), [false, true, false])
        XCTAssertFalse(p.roles[1].chips.contains(where: p.roles[1].warns))
    }

    func testAMacOlderThanTheWarningChipsStillOpensItsDeckWithEveryChipPlain() throws {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "deck", withExtension: "json", subdirectory: "Fixtures"))
        var answer = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let roles = try XCTUnwrap(answer["roles"] as? [[String: Any]])
        answer["roles"] = roles.map { role in role.filter { $0.key != "warn_chips" } }
        let older = try DeckPage.decode(JSONSerialization.data(withJSONObject: answer))
        XCTAssertEqual(older.roles.map(\.ref), try page().roles.map(\.ref))
        XCTAssertFalse(older.roles[0].chips.contains(where: older.roles[0].warns))
    }

    func testASwipeTakesTheTopCardAndWaitsEightSecondsBeforeItIsDue() throws {
        var q = try queue()
        let first = q.top
        let decision = try XCTUnwrap(q.decide(.discard, now: t0, id: "e1"))
        XCTAssertEqual(decision.role, first)
        XCTAssertEqual(q.cards.count, 2)
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(7.9)), [])
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(8)), [decision])
    }

    func testDeshacerBringsTheNewestWaitingCardBackOnlyInsideItsWait() throws {
        var q = try queue()
        let first = try XCTUnwrap(q.top)
        q.decide(.later, now: t0, id: "e1")
        XCTAssertNil(q.undoable(now: t0.addingTimeInterval(8)))
        XCTAssertNotNil(q.undo(now: t0.addingTimeInterval(7)))
        XCTAssertEqual(q.top, first)
        XCTAssertTrue(q.waiting.isEmpty)
    }

    func testPostularByASwipeIsRefusedForARoleBelowTheThresholdAndTheCardStays() throws {
        var q = try queue()
        q.decide(.discard, now: t0, id: "e1")
        q.decide(.discard, now: t0, id: "e2")
        let below = try XCTUnwrap(q.top)
        XCTAssertFalse(below.canApply)
        XCTAssertNil(q.decide(.apply, now: t0, id: "e3"))
        XCTAssertEqual(q.top, below)
        XCTAssertEqual(q.waiting.count, 2)
        XCTAssertNotNil(q.decide(.later, now: t0, id: "e4"))
    }

    func testDueTakesDecisionsFromTheFrontUpToTheFirstStillWaitingAndOneRequestGoesAtATime() throws {
        var q = try queue()
        let a = try XCTUnwrap(q.decide(.apply, now: t0, id: "a"))
        let b = try XCTUnwrap(q.decide(.discard, now: t0.addingTimeInterval(5), id: "b"))
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(9)), [a])
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(14)), [a, b])
        q.send([a, b])
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(14)), [], "nothing else goes while a request is on its way")
        XCTAssertNil(q.undoable(now: t0.addingTimeInterval(6)), "a decision on its way cannot be taken back")
        q.lost()
        XCTAssertEqual(q.due(now: t0.addingTimeInterval(14)), [a, b], "a lost answer leaves them due, to be sent again")
    }

    func testLeavingSendsEverythingNotYetAnsweredInTheOrderChosen() throws {
        var q = try queue()
        let a = try XCTUnwrap(q.decide(.apply, now: t0, id: "a"))
        let b = try XCTUnwrap(q.decide(.later, now: t0.addingTimeInterval(1), id: "b"))
        XCTAssertEqual(q.everything, [a, b])
    }

    func testTheBatchGoesAsTheWebDecksLoteWithEachEnvioInTheOrderChosen() throws {
        var q = try queue()
        let a = try XCTUnwrap(q.decide(.apply, now: t0, id: "id-a"))
        let b = try XCTUnwrap(q.decide(.discard, now: t0, id: "id-b"))
        let body = String(decoding: try DeckWire.body(csrf: "tok+en/1", batch: [a, b]), as: UTF8.self)
        let fields = Dictionary(uniqueKeysWithValues: body.split(separator: "&").map { pair -> (String, String) in
            let parts = pair.split(separator: "=", maxSplits: 1).map(String.init)
            return (parts[0], parts[1].removingPercentEncoding ?? "")
        })
        XCTAssertEqual(fields["csrf"], "tok+en/1")
        let lote = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(try XCTUnwrap(fields["lote"]).utf8)) as? [[String: String]])
        XCTAssertEqual(lote, [["r": a.role.ref, "d": "aplicar", "envio": "id-a"],
                              ["r": b.role.ref, "d": "descartar", "envio": "id-b"]])
        XCTAssertEqual(body.split(separator: "&").count, 2, "a separator inside a value is escaped")
    }

    func testARefusalReturnsItsCardWithTheMacsSentenceAndAcceptedOnesLeave() throws {
        var q = try queue()
        let a = try XCTUnwrap(q.decide(.apply, now: t0, id: "a"))
        let b = try XCTUnwrap(q.decide(.discard, now: t0, id: "b"))
        q.send([a, b])
        let said = "Ya postulaste a otra vacante de Synth Target 27. Marca «Sí, postular también a esta» para seguir."
        let refusals = q.answered([a, b], [DeckResult(ok: false, message: said), DeckResult(ok: true, message: "Descartada.")])
        XCTAssertEqual(refusals, [DeckRefusal(decision: a, message: said)])
        XCTAssertTrue(q.waiting.isEmpty)
        q.restore(a.role)
        XCTAssertEqual(q.top, a.role)
        XCTAssertEqual(q.cards.filter { $0.ref == a.role.ref }.count, 1)
    }

    // MARK: a second role of the same company

    let warning = "Ya postulaste a Earlier Role en Synth Target 27 el 20 nov 2026 y sigue en curso. Postular a varias vacantes de la misma empresa puede verse disperso. Si esta encaja mejor, puedes seguir: tú decides."

    func sameCompanyQueue() throws -> (DeckQueue, DeckRole) {
        let base = try page().roles[0]
        let role = DeckRole(ref: base.ref, key: base.key, title: base.title, score: base.score, verdict: "APPLY",
                            verdictLabel: "Postular", thresholds: base.thresholds, sameWarning: warning, canApply: true)
        return (DeckQueue(cards: [role], wait: 8), role)
    }

    func testPostularOnASameCompanyRoleAsksFirstAndDecidesNothingWithoutTheYes() throws {
        var (q, role) = try sameCompanyQueue()
        XCTAssertTrue(q.asksSameCompany)
        XCTAssertNil(q.decide(.apply, now: t0, id: "e1"))
        XCTAssertEqual(q.top, role)
        XCTAssertTrue(q.waiting.isEmpty)
        XCTAssertNotNil(q.decide(.later, now: t0, id: "e2"), "the other two choices never ask")
    }

    func testOnlyTheSheetsYesCarriesMismaEmpresaAndOnlyOnThatEntry() throws {
        var q = try queue()
        let plain = try XCTUnwrap(q.decide(.discard, now: t0, id: "id-a"))
        var (same, _) = try sameCompanyQueue()
        let yes = try XCTUnwrap(same.decide(.apply, now: t0, id: "id-b", sameCompany: true))
        XCTAssertTrue(yes.sameCompany)
        let body = String(decoding: try DeckWire.body(csrf: "t", batch: [plain, yes]), as: UTF8.self)
        let lote = try XCTUnwrap(body.split(separator: "&").last?.split(separator: "=", maxSplits: 1).last?.removingPercentEncoding)
        let entries = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(lote.utf8)) as? [[String: String]])
        XCTAssertEqual(entries, [["r": plain.role.ref, "d": "descartar", "envio": "id-a"],
                                 ["r": yes.role.ref, "d": "aplicar", "envio": "id-b", "misma_empresa": "1"]])
    }

    func testAYesTravelsOnlyWithPostularOnARoleTheMacWarnedAbout() throws {
        var (q, _) = try sameCompanyQueue()
        XCTAssertFalse(try XCTUnwrap(q.decide(.later, now: t0, id: "e1", sameCompany: true)).sameCompany)
        var plain = try queue()
        XCTAssertFalse(plain.asksSameCompany)
        XCTAssertFalse(try XCTUnwrap(plain.decide(.apply, now: t0, id: "e2", sameCompany: true)).sameCompany)
    }

    func testAYesGivenOnASheetNeverReachesAnotherRoleThatCameOnTop() throws {
        var (q, asked) = try sameCompanyQueue()
        let other = DeckRole(ref: "other", key: "other-key", title: "Other", score: 80, verdict: "APPLY",
                             verdictLabel: "Postular", thresholds: asked.thresholds, sameWarning: warning, canApply: true)
        q.restore(other)  // a refused card comes back while the sheet is open
        XCTAssertNil(q.decide(.apply, now: t0, id: "e1", sameCompany: true, ref: asked.ref))
        XCTAssertEqual(q.top, other)
        XCTAssertTrue(q.waiting.isEmpty)
        q.restore(asked)
        let decision = try XCTUnwrap(q.decide(.apply, now: t0, id: "e2", sameCompany: true, ref: asked.ref))
        XCTAssertEqual(decision.role, asked)
    }

    func testTheRefusalOfAWarnedRoleLeavesItsWarningToTheCardAndAnyOtherRefusalStays() throws {
        let (_, role) = try sameCompanyQueue()
        XCTAssertNil(role.note(forRefusal: warning + " Marca «Sí, postular también a esta» para seguir."))
        XCTAssertEqual(role.note(forRefusal: "No pasa tu puntaje mínimo."), "No pasa tu puntaje mínimo.")
    }

    func testTheAnswerKeepsTheWebDecksKeys() throws {
        let data = Data(#"{"resultados":[{"ok":true,"mensaje":"Listo.","aviso":false},{"ok":false,"mensaje":"No.","aviso":true}]}"#.utf8)
        let answer = try DeckAnswer.decode(data)
        XCTAssertEqual(answer.results, [DeckResult(ok: true, message: "Listo."), DeckResult(ok: false, message: "No.", warned: true)])
    }

    func testReloadingKeepsOutTheRolesWhoseDecisionIsStillWaiting() throws {
        var q = try queue()
        let all = q.cards
        q.decide(.discard, now: t0, id: "a")
        q.reload(all)
        XCTAssertEqual(q.cards.map { $0.ref }, all.dropFirst().map { $0.ref })
    }

    func testTheDeckAddressesCarryAKeyThePlusOfWhichIsNotASpace() {
        let e = Endpoint(host: "hunter-ci.test", secure: false)
        XCTAssertEqual(e.deck().absoluteString, "http://hunter-ci.test/telefono/decidir.json")
        XCTAssertEqual(e.deck(key: "https://x.test/a?b=c+d&e").absoluteString,
                       "http://hunter-ci.test/telefono/decidir.json?k=https%3A%2F%2Fx%2Etest%2Fa%3Fb%3Dc%2Bd%26e")
        XCTAssertEqual(e.decisions.absoluteString, "http://hunter-ci.test/disposicion")
    }
}
