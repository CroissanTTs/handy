// swift-tools-version: 5.9
import PackageDescription
import Foundation

// A plain clone remains buildable. Preparing the optional local XCFramework
// also installs the three verified weights and their upstream notices.
let packageRoot = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
let runtime = "Vendor/HandyWhisperRuntime.xcframework"
let voice = FileManager.default.fileExists(atPath: packageRoot.appendingPathComponent(runtime).path)
let voiceTargets: [Target] = voice ? [.binaryTarget(name: "HandyWhisperRuntime", path: runtime)] : []
let voiceLibraries: [LinkerSetting] = voice ? [
    .linkedLibrary("c++"), .linkedLibrary("z"),
    .linkedFramework("Accelerate"), .linkedFramework("CoreML"),
    .linkedFramework("AudioToolbox"), .linkedFramework("CoreAudio")
] : []

let package = Package(
    name: "OfficeDisplayCore",
    platforms: [.iOS(.v15), .macOS(voice ? "13.4" : "13.0")],
    products: [
        .library(name: "OfficeDisplayCore", targets: ["OfficeDisplayCore"]),
        .executable(name: "HandyPreview", targets: ["HandyPreview"])
    ],
    targets: voiceTargets + [
        .target(name: "OfficeDisplayCore", dependencies: voice ? ["HandyWhisperRuntime"] : [],
                resources: voice ? [.copy("VoiceAssets")] : [], linkerSettings: voiceLibraries),
        .executableTarget(name: "HandyPreview", dependencies: ["OfficeDisplayCore"],
                          path: "Example", sources: ["LANRemotePreviewApp.swift"]),
        .testTarget(name: "OfficeDisplayCoreTests", dependencies: ["OfficeDisplayCore"])
    ]
)
