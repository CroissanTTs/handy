import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCVisitTests: XCTestCase {
    private let key = Curve25519.Signing.PrivateKey()
    private let host = String(repeating: "a", count: 64)
    private let nonce = String(repeating: "b", count: 43)
    private let session = String(repeating: "c", count: 43)

    private func proof(_ channel: PCChannel, visit: PCVisit = .selected,
                       session: String? = nil) throws -> PCProof {
        try PCProof(identity: key, host: host, nonce: nonce, channel: channel, visit: visit, session: session)
    }

    func testSelectedMarkerIsSignedOnlyOnPermittedOutgoingChannels() throws {
        let label = "Handy Apple/Selected-v1"
        XCTAssertFalse(PCProof.validName(label))
        XCTAssertFalse(PCProof.isVisitor(label))
        for channel: PCChannel in [.desktop, .splitDesktop, .splitInput, .fileBrowser] {
            let ticket = channel == .splitInput ? session : nil
            let value = try proof(channel, session: ticket)
            XCTAssertEqual(value.name, label)
            XCTAssertEqual(value.key, key.publicKey.rawRepresentation.hex)
            var fields = ["LRPC1", host, nonce, channel.rawValue, label]
            if let ticket { fields.append(ticket) }
            let canonical = Data(fields.joined(separator: "\n").utf8)
            XCTAssertEqual(value.signature.utf8.count, 128)
            let signature = try Data(stride(from: 0, to: value.signature.count, by: 2).map {
                try XCTUnwrap(UInt8(value.signature.dropFirst($0).prefix(2), radix: 16))
            })
            XCTAssertTrue(key.publicKey.isValidSignature(signature, for: canonical))
            fields[4] = PCProof.appleName
            XCTAssertFalse(key.publicKey.isValidSignature(signature, for: Data(fields.joined(separator: "\n").utf8)))
            // Mac does not implement the Windows selected receiver. Its
            // generic challenge and verification must still reject slashes.
            XCTAssertThrowsError(try value.verify(host: host, nonce: nonce))
            XCTAssertThrowsError(try PCProof(identity: key, host: host, nonce: nonce,
                                             channel: channel, name: label, session: ticket))
        }
        for channel: PCChannel in [.pair, .files, .clipboard, .deviceName,
                                   .desktopRelease, .desktopOwner, .desktopStatus] {
            XCTAssertThrowsError(try proof(channel, session: channel.needsSession ? session : nil))
        }
        XCTAssertThrowsError(try proof(.splitInput))
        XCTAssertThrowsError(try proof(.splitInput, session: ""))
        XCTAssertThrowsError(try proof(.desktop, session: session))
    }

    func testRegularAndOneTimeProofsRemainCompatible() throws {
        for visit: PCVisit in [.regular, .guest] {
            for channel: PCChannel in [.pair, .desktop, .splitDesktop, .splitInput, .fileBrowser, .files, .clipboard] {
                let value = try proof(channel, visit: visit, session: channel.needsSession ? session : nil)
                XCTAssertEqual(value.name, visit == .regular ? "Handy Apple" : "Handy Apple Guest")
                XCTAssertEqual(try value.verify(host: host, nonce: nonce), key.publicKey.rawRepresentation)
            }
        }
    }

    func testSelectedScopeDoesNotInheritAdvertisedPersistentCapabilities() throws {
        let all = ["input", "input-v1", "files-v1", "files-v2", "clipboard-v1", "clipboard-runs-v1",
                   "clipboard-text-read-v1", "reconfigure", "display-mode", "viewport"]
        for split in [false, true] {
            for mode: PCMode in [.view, .desktop] {
                let features = try PCFeatures(platform: "windows", capabilities: all,
                                              splitMode: split ? mode : nil, selectedMode: mode)
                XCTAssertEqual(features.input, mode == .desktop)
                XCTAssertEqual(features.splitInput, split && mode == .desktop)
                XCTAssertFalse(features.clipboard || features.styledClipboard || features.canReadClipboardText)
                XCTAssertFalse(features.canChangeResolution)
                XCTAssertEqual(features.files, mode == .desktop)
                XCTAssertEqual(features.fileBrowser, mode == .desktop)
            }
        }
        for caps: [String]? in [nil, ["files-v1"]] {
            let features = try PCFeatures(platform: "windows", capabilities: caps, selectedMode: .desktop)
            XCTAssertFalse(features.files || features.input)
        }
        XCTAssertThrowsError(try PCFeatures(platform: "macos", capabilities: all, selectedMode: .desktop))
        XCTAssertThrowsError(try PCFeatures(platform: "windows", capabilities: all, selectedMode: .text))
    }

    func testSelectedFileClientRefusesFlatOperationsBeforeDialing() async throws {
        let files = PCFiles(host: "", pin: host, identity: key, visit: .selected)
        do {
            _ = try await files.list()
            XCTFail("Selected visits must not use files-v1")
        } catch TransferError.permission {}
    }
}
