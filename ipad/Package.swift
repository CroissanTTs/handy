// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "OfficeDisplayCore",
    platforms: [.iOS(.v15), .macOS(.v13)],
    products: [
        .library(name: "OfficeDisplayCore", targets: ["OfficeDisplayCore"]),
        .executable(name: "HandyPreview", targets: ["HandyPreview"])
    ],
    targets: [
        .target(name: "OfficeDisplayCore"),
        .executableTarget(name: "HandyPreview", dependencies: ["OfficeDisplayCore"],
                          path: "Example", sources: ["LANRemotePreviewApp.swift"]),
        .testTarget(name: "OfficeDisplayCoreTests", dependencies: ["OfficeDisplayCore"])
    ]
)
