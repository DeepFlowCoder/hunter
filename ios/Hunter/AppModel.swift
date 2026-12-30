import Foundation
import HunterCore
import Observation
import WidgetKit
import UIKit

enum Phase: Equatable {
    case pairing(message: String?)
    case locked(message: String?)
    case web
    case outage
    /// Something answered on the Mac's address and could not prove it holds this phone's key: nothing was sent to it.
    case notYourMac
}

/// The app's places. Por decidir is native; the lanes and pages after it are Hunter's own pages in the web view.
enum MainTab: Equatable {
    case decide, curso, despues, historial
    /// A role's case, opened from the deck: no tab of its own.
    case caso

    var path: String? {
        switch self {
        case .curso: return "/?carril=curso"
        case .despues: return "/?carril=despues"
        case .historial: return "/historial"
        case .decide, .caso: return nil
        }
    }
}

@MainActor
@Observable
final class AppModel {
    private static let hostKey = "pairedHost"

    var phase: Phase
    var webEpoch = 0
    /// How many times this launch asked for Face ID; the test build shows it, because the simulator can answer a prompt faster than a UI test can see the lock screen.
    var unlockAsks = 0
    /// The app key, read with Face ID; it signs the opening of each session and never leaves the phone.
    private(set) var key: DeviceKey?
    /// The session the Mac opened for this phone, which the web view and the deck send as their cookie.
    private(set) var session: MacSession?
    private(set) var leftAt: Date?
    var tab: MainTab = .decide
    /// The web view is made when the first page of the Mac is asked for, and kept after it.
    private(set) var webStarted = false
    private(set) var webPath = "/"
    private(set) var deck: DeckModel?
    let bridge = WebBridge()
    let notices = NoticeHandler()
    private let vault = Vault()
    private var unlocking = false
    private var opening: Task<MacSession?, Never>?
    private var openedAt: Date?

    init() {
        let host = UserDefaults.standard.string(forKey: Self.hostKey)
        phase = host == nil ? .pairing(message: nil) : .locked(message: nil)
        // A phone paired before the widget existed has its host only in the app's own defaults.
        if SharedStore.endpoint == nil, host != nil { SharedStore.endpoint = endpoint }
    }

    var endpoint: Endpoint? {
        UserDefaults.standard.string(forKey: Self.hostKey).map { Endpoint(host: $0, secure: !TestMode.on, port: TestMode.port) }
    }

    // MARK: pairing

    func pair(_ input: PairingInput) async {
        let host: String
        switch input {
        case .qr(let h, _), .code(let h, _): host = h
        }
        let endpoint = Endpoint(host: host, secure: !TestMode.on)
        do {
            var request = URLRequest(url: endpoint.pairing, timeoutInterval: 15)
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try PairingRequest(input).body()
            let (data, response) = try await URLSession(configuration: .ephemeral).data(for: request)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            if MacOutage.isOutage(status: status) { return phase = .pairing(message: Copy.outageTitle) }
            guard status == 200, let answer = try? JSONDecoder().decode(PairingResponse.self, from: data) else {
                let said = (try? JSONDecoder().decode(ServerError.self, from: data))?.error
                return phase = .pairing(message: said ?? Copy.pairFailed)
            }
            try vault.saveDevice(answer.appKey)
            try vault.saveExtensions(answer.extensionsKey)
            UserDefaults.standard.set(host, forKey: Self.hostKey)
            SharedStore.endpoint = Endpoint(host: host, secure: !TestMode.on, port: TestMode.port)
            WidgetCenter.shared.reloadAllTimelines()
            // Reading the key back asks Face ID, as every later opening does.
            await unlock()
        } catch let error where MacOutage.isOutage(error) {
            phase = .pairing(message: Copy.outageTitle + ". " + Copy.outageChecks[2])
        } catch is VaultError {
            phase = .pairing(message: Copy.storeFailed)
        } catch {
            phase = .pairing(message: Copy.pairFailed)
        }
    }

    func forget() {
        vault.clear()
        UIApplication.shared.unregisterForRemoteNotifications()
        UserDefaults.standard.removeObject(forKey: Self.hostKey)
        SharedStore.clear()
        WidgetCenter.shared.reloadAllTimelines()
        key = nil
        session = nil
        phase = .pairing(message: nil)
    }

    func unpaired() {
        forget()
        phase = .pairing(message: Copy.unpaired)
    }

    // MARK: widget

    /// The widget's tap, `hunter://decidir`: Por decidir, the deck. Nothing else in the address is read, so a link from
    /// outside cannot choose a page. Face ID has its say before the tab shows, as for every opening.
    func open(_ url: URL) {
        guard url.scheme == "hunter", url.host == "decidir" else { return }
        tab = .decide
    }

    // MARK: opening and leaving

    func unlock() async {
        guard !unlocking, endpoint != nil else { return }
        unlocking = true
        unlockAsks += 1
        defer { unlocking = false }
        phase = .locked(message: nil)
        let vault = vault
        let result: Result<DeviceKey, Error> = await Task.detached {
            Result { try vault.loadDevice(reason: Copy.unlockReason) }
        }.value
        switch result {
        case .success(let loaded):
            key = loaded
            leftAt = nil
            await connect()
        case .failure(VaultError.missing):
            unpaired()
        case .failure:
            phase = .locked(message: Copy.unlockFailed)
        }
    }

    /// Opens a session and the places that use it, from the start: Por decidir on top.
    private func connect() async {
        session = nil
        guard let opened = await openSession() else { return }
        session = opened
        webEpoch += 1
        makeDeck()
        tab = .decide
        webStarted = false
        webPath = "/"
        if let start = TestMode.startPath {
            tab = .curso
            webPath = start
            webStarted = true
        }
        phase = .web
    }

    /// `POST /api/sesion` signed with the app key, once the Mac proved it holds it. One opening at a time: a page and
    /// the deck that both lost their session wait for the same new one, because each opening ends the one before.
    private func openSession() async -> MacSession? {
        if let opening { return await opening.value }
        guard let endpoint, let key else { return nil }
        let task = Task { () -> MacSession? in
            switch await MacLink(endpoint: endpoint, key: key, purpose: .app).openSession() {
            case .opened(let opened): return opened
            case .refused(.unpaired): self.unpaired()
            case .refused(.notYourMac):
                // The deck's waiting decisions and its retry timers go with it, so nothing more reaches what answered
                // there; Reintentar deals a new deck from the Mac.
                self.deck = nil
                self.phase = .notYourMac
            case .refused(.outage): self.phase = .outage
            }
            return nil
        }
        opening = task
        let opened = await task.value
        opening = nil
        if opened != nil { openedAt = Date() }
        return opened
    }

    /// A page or the deck got the Mac's no-session answer: Hunter restarted, or a newer session replaced theirs. A
    /// request that carried an older session gets the current one. A session opened moments ago that is already
    /// refused means the Mac will not keep one: the outage screen then, never a loop.
    func renewSession(replacing stale: MacSession) async -> MacSession? {
        if let session, session != stale { return session }
        if opening == nil, let openedAt, Date().timeIntervalSince(openedAt) < 10 {
            phase = .outage
            return nil
        }
        guard let fresh = await openSession() else { return nil }
        session = fresh
        return fresh
    }

    func didEnterBackground(now: Date = Date()) async {
        bridge.closePresented()
        // The outage screens keep the key in memory too, so leaving them counts as leaving.
        guard phase == .web || phase == .outage || phase == .notYourMac else { return }
        leftAt = now
        // What answers on the Mac's address could not prove it is the Mac: leaving sends it nothing.
        guard phase != .notYourMac else { return }
        // The deck's decisions still waiting their eight seconds go now, in the order chosen.
        await deck?.flushNow()
        await bridge.beforeQuit()
    }

    func didBecomeActive(now: Date = Date()) async {
        // The widget's sentence is today's: use of the app is the cue to ask the Mac again.
        WidgetCenter.shared.reloadAllTimelines()
        switch phase {
        case .web, .outage, .notYourMac:
            let action = AwayClock.onReturn(leftAt: leftAt, now: now)
            leftAt = nil
            switch action {
            case .nothing:
                break
            case .unlock:
                key = nil
                session = nil
                await unlock()
            case .reload:
                // The page took no decision after hunterBeforeQuit; start it again from the Mac's state.
                if phase == .web {
                    bridge.reload()
                    await deck?.load()
                }
            }
        case .locked(let message) where message == nil:
            // After a refusal the person taps the button: reopening from the cancelled prompt must not ask again.
            await unlock()
        default:
            break
        }
    }

    /// «Reintentar» on either outage screen: a new challenge and a new session.
    func retry() {
        Task {
            if key == nil { await unlock() } else { await connect() }
        }
    }

    // MARK: places

    func select(_ new: MainTab) {
        tab = new
        if let path = new.path { show(path) }
    }

    /// A role's case, on the Mac's own page for it: where «Postular de todos modos» and its reason live.
    func openCase(_ role: DeckRole) {
        tab = .caso
        show("/vacante?k=" + (role.key.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""))
    }

    private func show(_ path: String) {
        if webStarted {
            if let endpoint, let url = endpoint.page(path) { bridge.load(url, timeout: endpoint.timeout(15)) }
        } else {
            webPath = path
            webStarted = true
        }
    }

    private func makeDeck() {
        guard let endpoint, let session else { return }
        let client = DeckClient(endpoint: endpoint, session: session) { [weak self] stale in
            await self?.renewSession(replacing: stale)
        }
        deck = DeckModel(client: client,
                         onOutage: { [weak self] in self?.phase = .outage },
                         onUnpaired: { [weak self] in self?.unpaired() })
    }
}
