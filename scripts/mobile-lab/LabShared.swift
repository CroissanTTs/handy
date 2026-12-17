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
// One process, one temporary identity. Never consult or mutate Keychain.
enum MemoryStore: ClientDeviceStore {
    static let key = Curve25519.Signing.PrivateKey()
    static var saved: String?
    static func read(_ account: String) -> Data? { account == "ed25519" ? key.rawRepresentation : nil }
    static func identity() -> Curve25519.Signing.PrivateKey { key }
    static func pin(_ address: String) -> String? { saved }
    static func remember(_ address: String, fingerprint: String) throws {
        guard address == "127.0.0.1", saved == nil else { throw LabError.invalid }
        saved = fingerprint
    }
    static func forget(_ address: String) { saved = nil }
}
#endif

enum LabError: Error { case invalid }

func labClock() -> Double {
    Double(DispatchTime.now().uptimeNanoseconds) / 1e9
}

// Only the two ephemeral processes know the random per-run nonce.
// No code, address, certificate or identity is included in the final report.
func proof(_ code: String, nonce: String) -> Data {
    Data(SHA256.hash(data: Data((nonce + "|" + code).utf8)))
}

func output(_ value: [String: Any], to url: URL) throws {
    try JSONSerialization.data(withJSONObject: value).write(to: url, options: .atomic)
}
