#if os(macOS)
import CryptoKit
import Foundation
import Security

/// Persist the encoded value in Keychain only. The self-signed leaf is pinned by PC clients.
public struct MacHostIdentity: Codable {
    private let key: Data
    private let certificate: Data

    public enum Failure: Error { case credentials, protocolError }

    public init() throws {
        let options = [kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecAttrKeySizeInBits: 2048] as CFDictionary
        guard let privateKey = SecKeyCreateRandomKey(options, nil),
              let bytes = SecKeyCopyExternalRepresentation(privateKey, nil) as Data? else {
            throw Failure.credentials
        }
        key = bytes
        // No key files or shell. Only a locally generated RSA key reaches stdin.
        let tool = Process(), input = Pipe(), output = Pipe()
        tool.executableURL = URL(fileURLWithPath: "/usr/bin/openssl")
        tool.arguments = ["req", "-x509", "-new", "-sha256", "-key", "/dev/stdin",
                          "-keyform", "DER", "-subj", "/CN=Handy", "-days", "3650", "-outform", "DER"]
        tool.standardInput = input
        tool.standardOutput = output
        tool.standardError = FileHandle.nullDevice
        try tool.run()
        try input.fileHandleForWriting.write(contentsOf: bytes)
        try input.fileHandleForWriting.close()
        certificate = output.fileHandleForReading.readDataToEndOfFile()
        tool.waitUntilExit()
        guard tool.terminationStatus == 0 else { throw Failure.credentials }
        _ = try identity()
    }

    var fingerprint: String { SHA256.hash(data: certificate).hex }

    func identity() throws -> SecIdentity {
        let options = [kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecAttrKeyClass: kSecAttrKeyClassPrivate] as CFDictionary
        guard let leaf = SecCertificateCreateWithData(nil, certificate as CFData),
              let privateKey = SecKeyCreateWithData(key as CFData, options, nil),
              let value = SecIdentityCreate(nil, leaf, privateKey) else { throw Failure.credentials }
        return value
    }
}
#endif
