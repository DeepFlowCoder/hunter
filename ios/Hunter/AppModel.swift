import Foundation
import HunterCore
import Observation

enum Phase: Equatable {
    case pairing(message: String?)
    case locked(message: String?)
    case web
    case outage
}

@MainActor
@Observable
final class AppModel {
    private static let hostKey = "pairedHost"

    var phase: Phase
    var webEpoch = 0
    private(set) var secret: DeviceSecret?
    private(set) var leftAt: Date?
    let bridge = WebBridge()
    private let vault = Vault()
    private var unlocking = false

    init() {
        phase = UserDefaults.standard.string(forKey: Self.hostKey) == nil
            ? .pairing(message: nil) : .locked(message: nil)
    }

    var endpoint: Endpoint? {
        UserDefaults.standard.string(forKey: Self.hostKey).map { Endpoint(host: $0, secure: !TestMode.on) }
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
            // Reading the credential back asks Face ID, as every later opening does.
            await unlock()
        } catch let error where MacOutage.isOutage(error) {
            phase = .pairing(message: Copy.outageTitle + ". " + Copy.outageChecks[2])
        } catch {
            phase = .pairing(message: Copy.storeFailed)
        }
    }

    func forget() {
        vault.clear()
        UserDefaults.standard.removeObject(forKey: Self.hostKey)
        secret = nil
        phase = .pairing(message: nil)
    }

    func unpaired() {
        forget()
        phase = .pairing(message: Copy.unpaired)
    }

    // MARK: opening and leaving

    func unlock() async {
        guard !unlocking, endpoint != nil else { return }
        unlocking = true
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
            phase = .web
        case .failure(VaultError.missing):
            unpaired()
        case .failure:
            phase = .locked(message: Copy.unlockFailed)
        }
    }

    func didEnterBackground(now: Date = Date()) async {
        guard phase == .web else { return }
        leftAt = now
        await bridge.beforeQuit()
    }

    func didBecomeActive(now: Date = Date()) async {
        switch phase {
        case .web:
            if AwayClock.needsUnlock(leftAt: leftAt, now: now) {
                secret = nil
                await unlock()
            } else {
                // The page took no decision after hunterBeforeQuit; start it again from the Mac's state.
                bridge.reload()
            }
        case .locked(let message) where message == nil:
            // After a refusal the person taps the button: reopening from the cancelled prompt must not ask again.
            await unlock()
        default:
            break
        }
    }

    func retry() {
        webEpoch += 1
        phase = .web
    }
}
