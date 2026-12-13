import CryptoKit
import Foundation
import Security

enum Devices {
    private static func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "org.lanremote.handy.pc",
         kSecAttrAccount as String: account]
    }

    static func read(_ account: String) throws -> Data? {
        var attributes = query(account)
        attributes[kSecReturnData as String] = true
        var result: CFTypeRef?
        let status = SecItemCopyMatching(attributes as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let bytes = result as? Data else { throw Failure.keychain }
        return bytes
    }

    static func add(_ account: String, _ data: Data) throws {
        var attributes = query(account)
        attributes[kSecValueData as String] = data
        attributes[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        guard SecItemAdd(attributes as CFDictionary, nil) == errSecSuccess else { throw Failure.keychain }
    }

    enum Failure: Error { case keychain, changed }

    static func identity() throws -> Curve25519.Signing.PrivateKey {
        if let data = try read("ed25519") {
            return try Curve25519.Signing.PrivateKey(rawRepresentation: data)
        }
        let key = Curve25519.Signing.PrivateKey()
        try add("ed25519", key.rawRepresentation)
        return key
    }

    static func pin(_ address: String) throws -> String? {
        try read("peer-" + address).map { String(decoding: $0, as: UTF8.self) }
    }

    static func remember(_ address: String, fingerprint: String) throws {
        if let current = try pin(address) {
            guard current == fingerprint else { throw Failure.changed }
        } else {
            try add("peer-" + address, Data(fingerprint.utf8))
        }
    }

    static func forget(_ address: String) throws {
        let status = SecItemDelete(query("peer-" + address) as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw Failure.keychain }
    }
}
