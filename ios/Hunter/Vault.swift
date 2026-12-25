import Foundation
import HunterCore
import LocalAuthentication
import Security

enum VaultError: Error {
    case status(OSStatus)
    case cancelled
    case missing
}

/// The two keys of a pairing; neither ever leaves the phone, they only sign (HunterCore's MacLink). The app key opens a
/// session on the Mac, so it sits behind Face ID with the device passcode as fallback. The extensions key opens only
/// the routes marked for extensions, so the widget, the notice and the share sheet can read it without Face ID: it
/// sits in the App Group's Keychain group.
struct Vault {
    static let service = SharedStore.service
    static let deviceAccount = "device"

    private func base(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: Self.service,
         kSecAttrAccount as String: account]
    }

    func saveDevice(_ key: DeviceKey) throws {
        var error: Unmanaged<CFError>?
        // The simulator has no passcode, and an item that requires one cannot be stored there.
        let protection = TestMode.on ? kSecAttrAccessibleWhenUnlockedThisDeviceOnly : kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly
        guard let access = SecAccessControlCreateWithFlags(
            nil, protection, [.biometryCurrentSet, .or, .devicePasscode], &error) else {
            throw VaultError.status(errSecParam)
        }
        SecItemDelete(base(Self.deviceAccount) as CFDictionary)
        var item = base(Self.deviceAccount)
        item[kSecValueData as String] = try JSONEncoder().encode(key)
        item[kSecAttrAccessControl as String] = access
        let status = SecItemAdd(item as CFDictionary, nil)
        guard status == errSecSuccess else { throw VaultError.status(status) }
    }

    /// Reads the app key: the system asks Face ID (or the passcode) here, and the call waits for the answer. The item an
    /// earlier version kept, a fixed credential, reads as missing, so that phone pairs again.
    func loadDevice(reason: String) throws -> DeviceKey {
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
            guard let data = out as? Data, let key = try? JSONDecoder().decode(DeviceKey.self, from: data) else {
                throw VaultError.missing
            }
            return key
        case errSecItemNotFound: throw VaultError.missing
        case errSecUserCanceled, errSecAuthFailed: throw VaultError.cancelled
        default: throw VaultError.status(status)
        }
    }

    func saveExtensions(_ key: DeviceKey) throws {
        SecItemDelete(extensionsQuery() as CFDictionary)
        var item = extensionsQuery()
        item[kSecValueData as String] = try JSONEncoder().encode(key)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let status = SecItemAdd(item as CFDictionary, nil)
        #if DEBUG
        // The share extension of the CI journey reads this copy when the ad hoc signed simulator build has no group entitlement.
        if TestMode.on { SharedStore.testExtensionsKey = key }
        #endif
        if status == errSecMissingEntitlement && TestMode.on { return }
        guard status == errSecSuccess else { throw VaultError.status(status) }
    }

    func loadExtensions() -> DeviceKey? { SharedStore.loadExtensionsKey() }

    private func extensionsQuery() -> [String: Any] { SharedStore.extensionsQuery() }

    func clear() {
        SecItemDelete(base(Self.deviceAccount) as CFDictionary)
        SecItemDelete(extensionsQuery() as CFDictionary)
        SharedStore.testExtensionsKey = nil
    }
}
