import Foundation

/// The CI journey's switch. Only a debug build honours it, so a release build can never build an http address or
/// skip the device passcode requirement of its Keychain item.
enum TestMode {
    static var on: Bool {
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("-HunterUITest")
        #else
        return false
        #endif
    }
}
