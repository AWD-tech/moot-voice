// swift-tools-version: 5.10
import PackageDescription
let package = Package(
    name: "MootPhoneCore",
    platforms: [.macOS(.v14), .iOS("18.0")],
    targets: [
        .target(name: "MootCore", path: "Core"),
        .target(name: "MootLab", path: "Lab"),
        .testTarget(name: "MootCoreTests", dependencies: ["MootCore","MootLab"], path: "Tests")
    ])
