// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "HunterCore",
    platforms: [.iOS("18.0"), .macOS(.v14)],
    products: [.library(name: "HunterCore", targets: ["HunterCore"])],
    targets: [
        .target(name: "HunterCore"),
        .testTarget(name: "HunterCoreTests", dependencies: ["HunterCore"], resources: [.copy("Fixtures")]),
    ]
)
