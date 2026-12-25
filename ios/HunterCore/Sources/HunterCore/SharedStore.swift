import Foundation
import Security

/// What the app, its widget, its notification extension and its share extension share through the App Group: the paired Mac's address
/// (host, plus the debug build's scheme and port), the extensions key (in the group's Keychain access group,
/// readable without Face ID) and the last sentence the widget showed. The extensions read the one address here.
public enum SharedStore {
    public static let appGroup = "group.io.github.deepflowcoder.hunter"
    public static let service = "io.github.deepflowcoder.hunter"
    public static let extensionsAccount = "extensions"

    private static let hostKey = "pairedHost"
    private static let secureKey = "pairedSecure"
    private static let portKey = "pairedPort"
    private static let sentenceKey = "widgetSentence"
    private static let testKey = "testExtensionsKey"

    private static var defaults: UserDefaults? { UserDefaults(suiteName: appGroup) }

    public static func extensionsQuery() -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
         kSecAttrAccount as String: extensionsAccount, kSecAttrAccessGroup as String: appGroup]
    }

    /// The extensions key, as `Vault.saveExtensions` stores it (JSON of a DeviceKey). An item of an earlier version,
    /// which held a fixed credential, reads as none, and the app asks to pair again when it opens.
    public static func loadExtensionsKey() -> DeviceKey? {
        var query = extensionsQuery()
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return try? JSONDecoder().decode(DeviceKey.self, from: data)
    }

    /// Debug builds only: the ad hoc signed simulator build of the CI journey may carry no Keychain group, so the app
    /// leaves a copy of the extensions key here for its extensions.
    public static var testExtensionsKey: DeviceKey? {
        get { defaults?.data(forKey: testKey).flatMap { try? JSONDecoder().decode(DeviceKey.self, from: $0) } }
        set { defaults?.set(newValue.flatMap { try? JSONEncoder().encode($0) }, forKey: testKey) }
    }

    /// The one address of the paired Mac that the widget, the notification extension and the share extension read. `secure` and `port`
    /// differ from the defaults only in the debug build the CI journey drives, which talks plain http to a test host.
    public static var endpoint: Endpoint? {
        get { defaults.flatMap(endpoint(in:)) }
        set {
            guard let defaults else { return }
            if let newValue { save(newValue, in: defaults) } else { forgetAddress(in: defaults) }
        }
    }

    public static func endpoint(in defaults: UserDefaults) -> Endpoint? {
        guard let host = defaults.string(forKey: hostKey) else { return nil }
        let port = defaults.integer(forKey: portKey)
        return Endpoint(host: host, secure: defaults.object(forKey: secureKey) as? Bool ?? true, port: port == 0 ? nil : port)
    }

    public static func save(_ endpoint: Endpoint, in defaults: UserDefaults) {
        defaults.set(endpoint.host, forKey: hostKey)
        defaults.set(endpoint.secure, forKey: secureKey)
        defaults.set(endpoint.port ?? 0, forKey: portKey)
    }

    public static func forgetAddress(in defaults: UserDefaults) {
        for key in [hostKey, secureKey, portKey] { defaults.removeObject(forKey: key) }
    }

    public static var sentence: CachedSentence? {
        get { defaults?.data(forKey: sentenceKey).flatMap { try? JSONDecoder().decode(CachedSentence.self, from: $0) } }
        set { defaults?.set(newValue.flatMap { try? JSONEncoder().encode($0) }, forKey: sentenceKey) }
    }

    /// Unpairing leaves nothing of the Mac's words in the group.
    public static func clear() {
        if let defaults { forgetAddress(in: defaults) }
        defaults?.removeObject(forKey: sentenceKey)
        defaults?.removeObject(forKey: testKey)
    }
}
