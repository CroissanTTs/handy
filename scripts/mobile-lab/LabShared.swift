import CryptoKit
import Foundation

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
