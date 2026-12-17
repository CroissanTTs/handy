#if os(macOS)
import CryptoKit
import Foundation
import Security

/// Persist the encoded value in Keychain only. The self-signed leaf is pinned by PC clients.
public struct MacHostIdentity: Codable {
    private let native: SecIdentity
    public let fingerprint: String

    public enum Failure: Error { case credentials, protocolError }

    public init() throws {
        let options = [kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecAttrKeySizeInBits: 2048] as CFDictionary
        guard let privateKey = SecKeyCreateRandomKey(options, nil),
              let bytes = SecKeyCopyExternalRepresentation(privateKey, nil) as Data? else {
            throw Failure.credentials
        }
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
        let certificate = output.fileHandleForReading.readDataToEndOfFile()
        tool.waitUntilExit()
        guard tool.terminationStatus == 0 else { throw Failure.credentials }
        try self.init(privateKey: privateKey, certificate: certificate)
    }

    private init(privateKey: SecKey, certificate: Data) throws {
        guard let leaf = SecCertificateCreateWithData(nil, certificate as CFData),
              let certified = SecCertificateCopyKey(leaf),
              let actual = SecKeyCopyPublicKey(privateKey),
              let expectedBytes = SecKeyCopyExternalRepresentation(certified, nil) as Data?,
              let actualBytes = SecKeyCopyExternalRepresentation(actual, nil) as Data?,
              expectedBytes == actualBytes,
              let identity = SecIdentityCreate(nil, leaf, privateKey) else { throw Failure.credentials }
        self.native = identity
        self.fingerprint = SHA256.hash(data: certificate).hex
    }

    // Preserve the original Keychain payload. Between explicit starts keep
    // the Security framework handle, not the serialized private key.
    private enum CodingKeys: String, CodingKey { case key, certificate }

    public init(from decoder: Decoder) throws {
        let record = try decoder.container(keyedBy: CodingKeys.self)
        let bytes = try record.decode(Data.self, forKey: .key)
        let certificate = try record.decode(Data.self, forKey: .certificate)
        let options = [kSecAttrKeyType: kSecAttrKeyTypeRSA, kSecAttrKeyClass: kSecAttrKeyClassPrivate] as CFDictionary
        guard let privateKey = SecKeyCreateWithData(bytes as CFData, options, nil) else { throw Failure.credentials }
        try self.init(privateKey: privateKey, certificate: certificate)
    }

    public func encode(to encoder: Encoder) throws {
        var key: SecKey?
        var leaf: SecCertificate?
        guard SecIdentityCopyPrivateKey(native, &key) == errSecSuccess, let key,
              SecIdentityCopyCertificate(native, &leaf) == errSecSuccess, let leaf,
              let bytes = SecKeyCopyExternalRepresentation(key, nil) as Data? else { throw Failure.credentials }
        var record = encoder.container(keyedBy: CodingKeys.self)
        try record.encode(bytes, forKey: .key)
        try record.encode(SecCertificateCopyData(leaf) as Data, forKey: .certificate)
    }

    func identity() throws -> SecIdentity { native }
}
#endif
