import Foundation
import Security

/// What the app and its widget share through the App Group: the paired Mac's host, the extensions credential (in the
/// group's Keychain access group, readable without Face ID) and the last sentence the widget showed.
public enum SharedStore {
    public static let appGroup = "group.io.github.deepflowcoder.hunter"
    public static let service = "io.github.deepflowcoder.hunter"
    public static let extensionsAccount = "extensions"

    private static let hostKey = "pairedHost"
    private static let sentenceKey = "widgetSentence"

    private static var defaults: UserDefaults? { UserDefaults(suiteName: appGroup) }

    public static func extensionsQuery() -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
         kSecAttrAccount as String: extensionsAccount, kSecAttrAccessGroup as String: appGroup]
    }

    public static func loadExtensionsCredential() -> String? {
        var query = extensionsQuery()
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// Debug builds only: the CI journey's server speaks http, and its ad hoc signed simulator build may carry no Keychain group.
    public static var testHttp: Bool {
        get { defaults?.bool(forKey: "testHttp") ?? false }
        set { defaults?.set(newValue, forKey: "testHttp") }
    }

    public static var testExtensionsCredential: String? {
        get { defaults?.string(forKey: "testExtensionsCredential") }
        set { defaults?.set(newValue, forKey: "testExtensionsCredential") }
    }

    public static var host: String? {
        get { defaults?.string(forKey: hostKey) }
        set { defaults?.set(newValue, forKey: hostKey) }
    }

    public static var sentence: CachedSentence? {
        get { defaults?.data(forKey: sentenceKey).flatMap { try? JSONDecoder().decode(CachedSentence.self, from: $0) } }
        set { defaults?.set(newValue.flatMap { try? JSONEncoder().encode($0) }, forKey: sentenceKey) }
    }

    /// Unpairing leaves nothing of the Mac's words in the group.
    public static func clear() {
        defaults?.removeObject(forKey: hostKey)
        defaults?.removeObject(forKey: sentenceKey)
        defaults?.removeObject(forKey: "testHttp")
        defaults?.removeObject(forKey: "testExtensionsCredential")
    }
}
