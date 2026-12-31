import CoreGraphics
import CryptoKit
import Foundation
#if targetEnvironment(simulator) || targetEnvironment(macCatalyst)
import OfficeDisplayCore
#endif

extension PCHostVideoStatus {
    /// Keep the same allowlisted snapshot that was available to the viewer.
    var labStatus: [String: Any]? {
        guard let codec, let reason, let fps else { return nil }
        return ["status_codec": codec.rawValue, "reason": reason.rawValue, "fps": fps]
    }
}

#if HANDY_ENTRY_CHECK && (targetEnvironment(simulator) || (targetEnvironment(macCatalyst) && HANDY_LINK_CHECK))
// Keep the same (32, 32) desktop marker reachable after rotation.
// Drive the real group placement to its bottom-left stop in the fixture only.
extension PCFloatingPlacement {
    static var markerPlacement: Self {
        let phone = CGSize(width: 750, height: 382)
        return Self().movingGroup(by: CGSize(width: 0, height: phone.height), in: phone).snapped(in: phone)
    }
}

// One process, one temporary identity. Never consult or mutate Keychain.
enum MemoryStore: ClientDeviceStore {
    static let key = Curve25519.Signing.PrivateKey()
    // The simulator control path and optional name actor share the same
    // temporary binding. No system keychain queries or account writes.
    private static let lock = NSLock()
    private static var binding: String?
    static var saved: String? { lock.withLock { binding } }
    static func read(_ account: String) -> Data? { account == "ed25519" ? key.rawRepresentation : nil }
    static func identity() -> Curve25519.Signing.PrivateKey { key }
    static func pin(_ address: String) -> String? { saved }
    static func remember(_ address: String, fingerprint: String) throws {
        try lock.withLock {
            guard address == "127.0.0.1", binding == nil else { throw LabError.invalid }
            binding = fingerprint
        }
    }
    static func forget(_ address: String) { lock.withLock { binding = nil } }
}
#endif

enum LabError: Error { case invalid }

/// Shared by the synthetic mobile controller and the in-memory receiver.
/// Compare the UTF-8 bytes so a normalization or an omitted blank line fails.
enum LabPaste {
    static let sentence = "  第一行  中 e\u{301}\n\n\n第二行  🙂  "
    static var short: Bool { ProcessInfo.processInfo.environment["LAB_PASTE_TEXT"] == "sentence" }
    static var join: Bool { short && ProcessInfo.processInfo.environment["LAB_PASTE_JOIN"] == "1" }
    static var mirroredText: String { short ? sentence : "从 iPad 复制的本机测试文字" }
    static let button = String(repeating: "\n  Handy 中🙂  \r\n\r\n\tsecond   line　e\u{301}  \n\n\n", count: 240)
    static let provider = "\t   virtual 键盘  \n\n\n\n\n\n\n\n  末尾   \t\n"
}

func labClock() -> Double {
    Double(DispatchTime.now().uptimeNanoseconds) / 1e9
}

/// Only the local PC video fixture paints these five blocks after the steady interval.
/// Read the decoded synthetic image, never a window or a display.
func labStopMarker(_ image: CGImage) -> Bool {
    guard let strip = image.cropping(to: CGRect(x: 64, y: 64, width: 160, height: 32)),
          let context = CGContext(data: nil, width: 5, height: 1, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue),
          let pixels = context.data?.assumingMemoryBound(to: UInt8.self) else { return false }
    context.interpolationQuality = .none
    context.draw(strip, in: CGRect(x: 0, y: 0, width: 5, height: 1))
    return (0..<5).allSatisfy { $0.isMultiple(of: 2) ? pixels[$0] > 210 : pixels[$0] < 45 }
}

// Only the two ephemeral processes know the random per-run nonce.
// No code, address, certificate or identity is included in the final report.
func proof(_ code: String, nonce: String) -> Data {
    Data(SHA256.hash(data: Data((nonce + "|" + code).utf8)))
}

func output(_ value: [String: Any], to url: URL) throws {
    try JSONSerialization.data(withJSONObject: value).write(to: url, options: .atomic)
}

#if os(macOS) || (targetEnvironment(macCatalyst) && HANDY_HIDDEN_VIDEO)
/// One unambiguous click per marker. Use the same clock and decoded pixels
/// for the windowless Mac controller and both hidden mobile layouts.
@MainActor
final class LabVideoClicks {
    private let context: CGContext
    private(set) var sent = [Double]()
    private(set) var markers = [Int]()
    var pending: Bool { sent.count < 40 }

    init() throws {
        guard let gray = CGContext(data: nil, width: 4, height: 2, bitsPerComponent: 8, bytesPerRow: 0,
                                   space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)
        else { throw LabError.invalid }
        context = gray
        context.interpolationQuality = .none
    }

    func record(_ image: CGImage) -> Bool {
        guard let ordinal = readClick(image) else { return false }
        markers.append(ordinal)
        return true
    }

    static func waitForSlot(_ index: Int, from start: Double) async throws {
        // Absolute times walk through the capture phases, independent of callbacks.
        let target = start + 2.1 + Double(index) * 0.393
        let delay = target - labClock()
        if delay > 0 { try await Task.sleep(nanoseconds: UInt64((delay * 1e9).rounded(.up))) }
        guard labClock() - target < 0.1 else { throw LabError.invalid }
    }

    func next(from start: Double, input: (PCInput) -> Void) async throws {
        try await Self.waitForSlot(sent.count, from: start)
        guard pending else { throw LabError.invalid }
        let button = sent.count.isMultiple(of: 2) ? 1 : 3
        sent.append(labClock())
        input(.click(32, 32, button, true))
        input(.click(32, 32, button, false))
    }

    // Read only the decoded synthetic frame. An ambiguous cell invalidates
    // the measurement instead of silently treating a later image as the first.
    private func readClick(_ image: CGImage) -> Int? {
        guard let tile = image.cropping(to: CGRect(x: 0, y: 0, width: 64, height: 64)),
              let bytes = context.data?.assumingMemoryBound(to: UInt8.self) else { return nil }
        context.draw(tile, in: CGRect(x: 0, y: 0, width: 4, height: 2))
        var value = 0
        for index in 0..<8 {
            let level = bytes[index / 4 * context.bytesPerRow + index % 4]
            if level > 180 { value |= 1 << index }
            else if level >= 75 { return nil }
        }
        return (128...168).contains(value) ? value - 128 : nil
    }
}
#endif
