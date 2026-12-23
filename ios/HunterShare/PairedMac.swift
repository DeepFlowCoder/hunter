import Foundation
import HunterCore
import Security

/// What the extension may read of the pairing: the Mac's host and the extensions credential, through HunterCore's
/// SharedStore. Nothing here names the device credential.
enum PairedMac {
    struct Paired {
        let endpoint: Endpoint
        let credential: String
    }

    static func paired() -> Paired? {
        guard let host = SharedStore.host else { return nil }
        var secure = true
        #if DEBUG
        secure = !SharedStore.testHttp
        #endif
        guard let credential = credential() else { return nil }
        return Paired(endpoint: Endpoint(host: host, secure: secure), credential: credential)
    }

    private static func credential() -> String? {
        if let stored = SharedStore.loadExtensionsCredential() { return stored }
        #if DEBUG
        // The ad hoc signed simulator build of the CI journey may carry no Keychain group; its app then keeps the
        // credential in the group's defaults instead. A release build has no such path.
        return SharedStore.testExtensionsCredential
        #else
        return nil
        #endif
    }
}
