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
    private(set) var secret: DeviceSecret?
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

    init() {
        let host = UserDefaults.standard.string(forKey: Self.hostKey)
        phase = host == nil ? .pairing(message: nil) : .locked(message: nil)
        // A phone paired before the widget existed has its host only in the app's own defaults.
        if SharedStore.host == nil { SharedStore.host = host }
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
            try vault.saveDevice(DeviceSecret(credential: answer.credencial, cookieName: answer.cookie, seconds: answer.segundos))
            try vault.saveExtensions(answer.extensiones)
            UserDefaults.standard.set(host, forKey: Self.hostKey)
            SharedStore.host = host
            #if DEBUG
            SharedStore.testHttp = TestMode.on
            #endif
            WidgetCenter.shared.reloadAllTimelines()
            if let shared = UserDefaults(suiteName: Notice.Shared.group) {
                Notice.Shared.save(Endpoint(host: host, secure: !TestMode.on, port: TestMode.port), in: shared)
            }
            // Reading the credential back asks Face ID, as every later opening does.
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
        if let shared = UserDefaults(suiteName: Notice.Shared.group) { Notice.Shared.clear(shared) }
        UIApplication.shared.unregisterForRemoteNotifications()
        UserDefaults.standard.removeObject(forKey: Self.hostKey)
        SharedStore.clear()
        WidgetCenter.shared.reloadAllTimelines()
        secret = nil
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
        let result: Result<DeviceSecret, Error> = await Task.detached {
            Result { try vault.loadDevice(reason: Copy.unlockReason) }
        }.value
        switch result {
        case .success(let loaded):
            secret = loaded
            leftAt = nil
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
        case .failure(VaultError.missing):
            unpaired()
        case .failure:
            phase = .locked(message: Copy.unlockFailed)
        }
    }

    func didEnterBackground(now: Date = Date()) async {
        bridge.closePresented()
        // The outage screen keeps the credential in memory too, so leaving it counts as leaving.
        guard phase == .web || phase == .outage else { return }
        leftAt = now
        // The deck's decisions still waiting their eight seconds go now, in the order chosen.
        await deck?.flushNow()
        await bridge.beforeQuit()
    }

    func didBecomeActive(now: Date = Date()) async {
        // The widget's sentence is today's: use of the app is the cue to ask the Mac again.
        WidgetCenter.shared.reloadAllTimelines()
        switch phase {
        case .web, .outage:
            let action = AwayClock.onReturn(leftAt: leftAt, now: now)
            leftAt = nil
            switch action {
            case .nothing:
                break
            case .unlock:
                secret = nil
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

    func retry() {
        guard secret != nil else {
            Task { await unlock() }
            return
        }
        webEpoch += 1
        makeDeck()
        phase = .web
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
            if let url = endpoint?.page(path) { bridge.load(url) }
        } else {
            webPath = path
            webStarted = true
        }
    }

    private func makeDeck() {
        guard let endpoint, let secret else { return }
        deck = DeckModel(client: DeckClient(endpoint: endpoint, secret: secret),
                         onOutage: { [weak self] in self?.phase = .outage },
                         onUnpaired: { [weak self] in self?.unpaired() })
    }
}
