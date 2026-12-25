import Foundation
import HunterCore

/// What the extension may read of the pairing: the Mac's host and the extensions key, through HunterCore's
/// SharedStore. Nothing here names the app key.
enum PairedMac {
    struct Paired {
        let endpoint: Endpoint
        let key: DeviceKey
    }

    static func paired() -> Paired? {
        guard let endpoint = SharedStore.endpoint, let key = key() else { return nil }
        return Paired(endpoint: endpoint, key: key)
    }

    private static func key() -> DeviceKey? {
        if let stored = SharedStore.loadExtensionsKey() { return stored }
        #if DEBUG
        // The ad hoc signed simulator build of the CI journey may carry no Keychain group; its app then keeps the
        // key in the group's defaults instead. A release build has no such path.
        return SharedStore.testExtensionsKey
        #else
        return nil
        #endif
    }
}
