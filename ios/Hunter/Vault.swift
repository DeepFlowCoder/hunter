import Foundation
import HunterCore
import LocalAuthentication
import Security

struct DeviceSecret: Codable, Equatable {
    let credential: String
    let cookieName: String
    let seconds: Int
}

enum VaultError: Error {
    case status(OSStatus)
    case cancelled
    case missing
}

/// The two credentials of a pairing. The device credential opens Hunter's pages, so it sits behind Face ID with the
/// device passcode as fallback. The extensions credential opens only the routes marked for extensions, so a widget
/// or notification extension can read it without Face ID: it sits in the App Group's Keychain group.
struct Vault {
    static let service = SharedStore.service
    static let deviceAccount = "device"

    private func base(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: Self.service,
         kSecAttrAccount as String: account]
    }

    func saveDevice(_ secret: DeviceSecret) throws {
        var error: Unmanaged<CFError>?
        // The simulator has no passcode, and an item that requires one cannot be stored there.
        let protection = TestMode.on ? kSecAttrAccessibleWhenUnlockedThisDeviceOnly : kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly
        guard let access = SecAccessControlCreateWithFlags(
            nil, protection, [.biometryCurrentSet, .or, .devicePasscode], &error) else {
            throw VaultError.status(errSecParam)
        }
        SecItemDelete(base(Self.deviceAccount) as CFDictionary)
        var item = base(Self.deviceAccount)
        item[kSecValueData as String] = try JSONEncoder().encode(secret)
        item[kSecAttrAccessControl as String] = access
        let status = SecItemAdd(item as CFDictionary, nil)
        guard status == errSecSuccess else { throw VaultError.status(status) }
    }

    /// Reads the device credential: the system asks Face ID (or the passcode) here, and the call waits for the answer.
    func loadDevice(reason: String) throws -> DeviceSecret {
        let context = LAContext()
        context.localizedReason = reason
        var query = base(Self.deviceAccount)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        query[kSecUseAuthenticationContext as String] = context
        var out: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &out)
        switch status {
        case errSecSuccess:
            guard let data = out as? Data, let secret = try? JSONDecoder().decode(DeviceSecret.self, from: data) else {
                throw VaultError.missing
            }
            return secret
        case errSecItemNotFound: throw VaultError.missing
        case errSecUserCanceled, errSecAuthFailed: throw VaultError.cancelled
        default: throw VaultError.status(status)
        }
    }

    func saveExtensions(_ credential: String) throws {
        SecItemDelete(extensionsQuery() as CFDictionary)
        var item = extensionsQuery()
        item[kSecValueData as String] = Data(credential.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let status = SecItemAdd(item as CFDictionary, nil)
        #if DEBUG
        // The share extension of the CI journey reads this copy when the ad hoc signed simulator build has no group entitlement.
        if TestMode.on { SharedStore.testExtensionsCredential = credential }
        #endif
        if status == errSecMissingEntitlement && TestMode.on { return }
        guard status == errSecSuccess else { throw VaultError.status(status) }
    }

    func loadExtensions() -> String? { SharedStore.loadExtensionsCredential() }

    private func extensionsQuery() -> [String: Any] { SharedStore.extensionsQuery() }

    func clear() {
        SecItemDelete(base(Self.deviceAccount) as CFDictionary)
        SecItemDelete(extensionsQuery() as CFDictionary)
        SharedStore.testExtensionsCredential = nil
    }
}
