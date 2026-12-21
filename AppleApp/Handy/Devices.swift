import CryptoKit
import Foundation
import Security
import LocalAuthentication
import OfficeDisplayCore

enum Devices {
    private static func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "org.lanremote.handy.pc",
         kSecAttrAccount as String: account]
    }

    static func read(_ account: String) throws -> Data? {
        try read(account, quiet: false)
    }

    // Optional background name exchange must not prompt the person watching a desktop.
    // A locked or unauthorized item makes the exchange fail closed, without changing trust.
    private static func access(_ account: String, quiet: Bool) -> [String: Any] {
        var attributes = query(account)
        if quiet {
            let context = LAContext()
            context.interactionNotAllowed = true
            attributes[kSecUseAuthenticationContext as String] = context
        }
        return attributes
    }

    private static func read(_ account: String, quiet: Bool) throws -> Data? {
        var attributes = access(account, quiet: quiet)
        attributes[kSecReturnData as String] = true
        var result: CFTypeRef?
        let status = SecItemCopyMatching(attributes as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let bytes = result as? Data else { throw Failure.keychain }
        return bytes
    }

    static func add(_ account: String, _ data: Data, quiet: Bool = false) throws {
        var attributes = access(account, quiet: quiet)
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

    /// Separate key, same device-only Keychain policy. Consult it only for a
    /// deliberate edit or after successful TLS negotiation with an approved peer.
    private static func nameKey() throws -> Curve25519.Signing.PrivateKey {
        let account = "device-name-ed25519-v1"
        if let data = try read(account, quiet: true) { return try Curve25519.Signing.PrivateKey(rawRepresentation: data) }
        let fresh = Curve25519.Signing.PrivateKey()
        try add(account, fresh.rawRepresentation, quiet: true)
        return fresh
    }

    // Presence is passive. Neither consult the interactive identity() path nor
    // create, replace or migrate credentials while scrolling the directory.
    static func probeCredentials(_ address: String) throws -> (pin: String, key: Data)? {
        guard let raw = try read("peer-" + address, quiet: true),
              let key = try read("ed25519", quiet: true) else { return nil }
        return (String(decoding: raw, as: UTF8.self), key)
    }

    static let nameDirectoryKey = "Handy.device-names.v1"
    @MainActor static let directory = PCDeviceNames(
        kind: LocalArtwork.kind ?? .iphone,
        load: { UserDefaults.standard.data(forKey: nameDirectoryKey) },
        save: { UserDefaults.standard.set($0, forKey: nameDirectoryKey) },
        signingKey: { try nameKey() },
        pin: { try read("peer-" + $0, quiet: true).map { String(decoding: $0, as: UTF8.self) } },
        identity: { try read("ed25519", quiet: true) }
    )

    #if os(macOS)
    // Never display a Keychain prompt as a side effect of launching or waking.
    // A missing identity beside an existing trust record is a recovery case.
    private static let pairedControllers = "mac-paired-controllers-v1"

    static func receiverIdentity(quiet: Bool) throws -> Data? {
        if let identity = try read("host-tls", quiet: quiet) { return identity }
        guard try read(pairedControllers, quiet: quiet) == nil else { throw Failure.changed }
        return nil
    }

    @MainActor
    static func receiverPairings(host: String, quiet: Bool) throws -> MacPairings {
        let account = pairedControllers
        return try MacPairings(host: host, data: read(account, quiet: quiet)) { old, new in
            // Use this signed process's device-only Keychain item. Do not
            // overwrite an unreadable item or a newer record from another launch.
            guard try read(account, quiet: true) == old else { throw Failure.changed }
            if old == nil { return try add(account, new, quiet: true) }
            let update = [kSecValueData as String: new]
            guard SecItemUpdate(access(account, quiet: true) as CFDictionary,
                                update as CFDictionary) == errSecSuccess else { throw Failure.keychain }
        }
    }
    #endif

    static func quietPin(_ address: String) throws -> String? {
        try read("peer-" + address, quiet: true).map { String(decoding: $0, as: UTF8.self) }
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
