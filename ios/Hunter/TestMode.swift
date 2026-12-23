import Foundation

/// The CI journey's switch. Only a debug build honours it, so a release build can never build an http address or
/// skip the device passcode requirement of its Keychain item.
enum TestMode {
    /// `-HunterUITestPort 59999` aims the app at a port where nothing listens, to show «Tu Mac no contesta».
    static var port: Int? {
        #if DEBUG
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "-HunterUITestPort"), index + 1 < args.count else { return nil }
        return Int(args[index + 1])
        #else
        return nil
        #endif
    }

    /// `-HunterUITestStartPath /x?k=1` opens that page of the Mac instead of the home, to reach a download.
    static var startPath: String? {
        #if DEBUG
        let args = ProcessInfo.processInfo.arguments
        guard let index = args.firstIndex(of: "-HunterUITestStartPath"), index + 1 < args.count else { return nil }
        return args[index + 1]
        #else
        return nil
        #endif
    }

    static var on: Bool {
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("-HunterUITest")
        #else
        return false
        #endif
    }
}
