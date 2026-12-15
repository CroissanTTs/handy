import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCFileTests: XCTestCase {
    private var folder: URL!

    override func setUpWithError() throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
    }

    override func tearDownWithError() throws { try FileManager.default.removeItem(at: folder) }

    func testWindowsFlatNames() throws {
        for name in ["", ".", "..", "../x", "folder/name", "a\\b", "a:b", "nul", "CON.txt",
                     "Com¹.log", "lpt0", "PRN .csv", "a.", "a ", "bad\u{0}name", "a\nb",
                     ".LanRemote-tmp-hidden", String(repeating: "😀", count: 128)] {
            XCTAssertThrowsError(try PCFileEntry(name, size: 0), name)
        }
        for name in ["文件 01.txt", "CONtext.md", " AUX.txt", "资料 😀.png", String(repeating: "x", count: 255)] {
            XCTAssertNoThrow(try PCFileEntry(name, size: 0), name)
        }
        XCTAssertThrowsError(try PCFileEntry("x", size: -1))
    }

    func testBrowserUsesSeparateSignedChannelAndBoundedComponents() throws {
        let key = Curve25519.Signing.PrivateKey()
        let pin = String(repeating: "a", count: 64), nonce = String(repeating: "B", count: 43)
        let proof = try PCProof(identity: key, host: pin, nonce: nonce, channel: .fileBrowser, name: "test")
        XCTAssertEqual(proof.codec.rawValue, "files-v2")
        XCTAssertEqual(try proof.verify(host: pin, nonce: nonce), key.publicKey.rawRepresentation)
        let features = try PCFeatures(platform: "macos", capabilities: ["files-v2"])
        XCTAssertTrue(features.files && features.fileBrowser)
        let drive = try PCFileLocation(root: "V", label: "V:\\", writable: true)
        let nested = try drive.child("工作 资料").child("A 📷")
        XCTAssertEqual(nested.path, ["工作 资料", "A 📷"])
        XCTAssertEqual(try nested.ancestor(0), drive)
        XCTAssertThrowsError(try nested.ancestor(3))
        for invalid in ["", "C:", "../x", "folder/file", String(repeating: "a", count: 49)] {
            XCTAssertThrowsError(try PCFileLocation(root: invalid, label: "V", writable: true))
        }
        for invalid in [[".."], ["/"], ["bad\\name"], ["A:stream"], ["a."], ["COM1.txt"],
                        Array(repeating: "ok", count: 65),
                        Array(repeating: String(repeating: "界", count: 250), count: 11)] {
            XCTAssertThrowsError(try PCFileLocation(root: "V", label: "V", writable: true, path: invalid))
        }
    }

    #if os(macOS)
    func testDeviceRootsRemainPinnedAndCannotFollowLinksOrBypassReadOnly() throws {
        let fm = FileManager.default
        let volume = folder.appendingPathComponent("fixture")
        let nested = volume.appendingPathComponent("folder")
        try fm.createDirectory(at: nested, withIntermediateDirectories: true)
        try Data([1]).write(to: nested.appendingPathComponent("allowed"))
        try Data([2]).write(to: folder.appendingPathComponent("outside"))
        try fm.createSymbolicLink(at: volume.appendingPathComponent("alias"), withDestinationURL: folder)
        try fm.linkItem(at: folder.appendingPathComponent("outside"), to: volume.appendingPathComponent("linked"))
        let closed = try MacFileShare(folder: volume, device: false, writable: false) {
            XCTFail("No device grant"); return []
        }
        XCTAssertEqual(try closed.roots().map(\.root), ["transfer"])
        XCTAssertThrowsError(try closed.directory(root: "other", path: [], writing: false))
        XCTAssertThrowsError(try closed.directory(root: "transfer", path: [], writing: true))
        var discoveryCount = 0
        let share = try MacFileShare(folder: nil, device: true, writable: false) {
            discoveryCount += 1
            return [volume]
        }
        XCTAssertEqual(discoveryCount, 0)
        let root = try XCTUnwrap(share.roots().first)
        XCTAssertFalse(root.writable)
        XCTAssertTrue(share.device)
        let directory = try share.directory(root: root.root, path: [], writing: false)
        let rows = try directory.page(0, tree: true).entries
        XCTAssertEqual(rows.map(\.name), ["folder"])
        XCTAssertTrue(try XCTUnwrap(rows.first).isDirectory)
        for path in [["alias"], [".."], ["/"], ["folder", ".."]] {
            XCTAssertThrowsError(try share.directory(root: root.root, path: path, writing: false))
        }
        XCTAssertThrowsError(try share.directory(root: root.root, path: ["folder"], writing: true))
        XCTAssertThrowsError(try share.directory(root: "transfer", path: [], writing: false))
        let relocated = folder.appendingPathComponent("moved")
        try fm.moveItem(at: volume, to: relocated)
        try fm.createSymbolicLink(at: volume, withDestinationURL: folder)
        let stillPinned = try share.directory(root: root.root, path: ["folder"], writing: false)
        XCTAssertEqual(try stillPinned.page(0).entries.map(\.name), ["allowed"])
        XCTAssertEqual(discoveryCount, 1)
    }
    #endif

    func testInvalidTransferIsNeverPublished() throws {
        let directory = try TransferDirectory(folder)
        let content = Data("合成".utf8)
        let hash = SHA256.hash(data: content).hex
        do {
            let sink = try TransferSink(directory: directory, name: "bad", size: Int64(content.count))
            try sink.append(content)
            XCTAssertThrowsError(try sink.append(Data([1])))
            XCTAssertThrowsError(try sink.finish(size: Int64(content.count), hash: hash.uppercased()))
        }
        do {
            let sink = try TransferSink(directory: directory, name: "short", size: Int64(content.count + 1))
            try sink.append(content)
            XCTAssertThrowsError(try sink.finish(size: Int64(content.count), hash: hash))
        }
        do {
            let sink = try TransferSink(directory: directory, name: "oversized", size: nil)
            XCTAssertThrowsError(try sink.append(Data(count: 65537)))
        }
        XCTAssertThrowsError(try TransferSink(directory: directory, name: "../outside", size: 0))
        XCTAssertThrowsError(try TransferSink(directory: directory, name: "huge", size: Int64.max))
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: folder.path).isEmpty)
    }

    func testCleanupDoesNotDeleteAReplacedTemporaryFile() throws {
        let fm = FileManager.default
        let directory = try TransferDirectory(folder)
        var sink: TransferSink? = try TransferSink(directory: directory, name: "saved", size: 0)
        let temporary = try XCTUnwrap(fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil).first)
        try fm.moveItem(at: temporary, to: folder.appendingPathComponent("moved"))
        try Data([42]).write(to: temporary)
        XCTAssertThrowsError(try sink?.finish(size: 0, hash: SHA256.hash(data: Data()).hex))
        sink = nil
        XCTAssertEqual(try Data(contentsOf: temporary), Data([42]))
        XCTAssertFalse(fm.fileExists(atPath: folder.appendingPathComponent("saved").path))
    }

    func testFullLengthCollisionPreservesExtensionAndOriginal() throws {
        let directory = try TransferDirectory(folder)
        let name = String(repeating: "a", count: 251) + ".txt"
        try Data([7]).write(to: folder.appendingPathComponent(name))
        let sink = try TransferSink(directory: directory, name: name, size: 0)
        let saved = try sink.finish(size: 0, hash: SHA256.hash(data: Data()).hex)
        XCTAssertEqual(saved, String(repeating: "a", count: 247) + " (1).txt")
        XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(name)), Data([7]))
    }

    func testEmptyAndConcurrentWritersNeverReplaceEachOther() async throws {
        let base = try XCTUnwrap(folder)
        let names = try await withThrowingTaskGroup(of: String.self) { group in
            for _ in 0..<8 {
                group.addTask {
                    let sink = try TransferSink(directory: TransferDirectory(base), name: "空 白.bin", size: 0)
                    return try sink.finish(size: 0, hash: SHA256.hash(data: Data()).hex)
                }
            }
            var saved = Set<String>()
            for try await name in group { saved.insert(name) }
            return saved
        }
        XCTAssertEqual(names.count, 8)
        XCTAssertTrue(names.contains("空 白.bin"))
        XCTAssertTrue(names.contains("空 白 (7).bin"))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: base.path).count, 8)
    }

    func testCancellationRemovesUnfinishedFile() async throws {
        let base = try XCTUnwrap(folder)
        let task = Task {
            let sink = try TransferSink(directory: TransferDirectory(base), name: "interrupted", size: nil)
            try sink.append(Data(count: 256))
            withUnsafeCurrentTask { $0?.cancel() }
            return try sink.finish(size: 256, hash: SHA256.hash(data: Data(count: 256)).hex)
        }
        do { _ = try await task.value; XCTFail("Cancelled data was published") }
        catch is CancellationError {}
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: base.path).isEmpty)
    }

    func testSourceRejectsLinksAndChanges() throws {
        let source = folder.appendingPathComponent("file")
        try Data([1,2,3]).write(to: source)
        let selected = try TransferSource(selected: source)
        try Data([4,5]).write(to: source)
        XCTAssertThrowsError(try selected.checkUnchanged())
        let symbolic = folder.appendingPathComponent("symbolic")
        try FileManager.default.createSymbolicLink(at: symbolic, withDestinationURL: source)
        XCTAssertThrowsError(try TransferSource(selected: symbolic))
        try FileManager.default.linkItem(at: source, to: folder.appendingPathComponent("other"))
        XCTAssertThrowsError(try TransferSource(selected: source))
        XCTAssertThrowsError(try TransferSource(selected: folder))
    }

    #if os(macOS)
    func testFinderHiddenAndCombiningDotFilesArePrivate() throws {
        let dir = try TransferDirectory(folder)
        let finder = folder.appendingPathComponent("private.txt")
        try Data([1]).write(to: finder)
        XCTAssertEqual(chflags(finder.path, UInt32(UF_HIDDEN)), 0)
        let dot = ".\u{301}private.txt"
        try Data([2]).write(to: folder.appendingPathComponent(dot))
        XCTAssertTrue(try dir.page(0).entries.isEmpty)
        for name in [finder.lastPathComponent, dot] {
            XCTAssertThrowsError(try TransferSource(shared: dir, name: name))
        }
    }

    func testListingIsFlatAndPaginated() throws {
        let dir = try TransferDirectory(folder)
        let fm = FileManager.default
        for i in 0..<65 { try Data([1]).write(to: folder.appendingPathComponent("传输\(i)")) }
        let hidden = folder.appendingPathComponent(".hidden")
        try Data([2]).write(to: hidden)
        try fm.createSymbolicLink(at: folder.appendingPathComponent("alias"), withDestinationURL: hidden)
        try fm.createDirectory(at: folder.appendingPathComponent("sub"), withIntermediateDirectories: false)
        let first = try dir.page(0)
        let last = try dir.page(64)
        XCTAssertEqual(first.entries.count, 64)
        XCTAssertTrue(first.more)
        XCTAssertEqual(last.entries.count, 1)
        XCTAssertFalse(last.more)
        XCTAssertEqual(Set((first.entries + last.entries).map(\.id)).count, 65)
        XCTAssertEqual(try dir.page(0).entries, first.entries)
        for bad in [".hidden", "sub", "alias", "../outside", "/abs"] {
            XCTAssertThrowsError(try TransferSource(shared: dir, name: bad))
        }
    }
    #endif

    private func pairedFileChannel() async throws -> (PCFiles, Curve25519.Signing.PrivateKey, UInt16, String) {
        let env = ProcessInfo.processInfo.environment
        guard let port = UInt16(env["HANDY_FILE_PORT"] ?? ""), let pin = env["HANDY_FILE_PIN"],
              let directory = env["HANDY_FILE_TEST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let key = Curve25519.Signing.PrivateKey()
        let client = PCFiles(host: "127.0.0.1", pin: pin, identity: key, port: port)
        do { _ = try await client.list(); XCTFail("Unpaired device was accepted") }
        catch TransferError.permission {}
        let paired = expectation(description: "synthetic approval")
        let pair = PCSession(identity: key, mode: .desktop, pair: true) { event in
            if case .paired(let fingerprint) = event { XCTAssertEqual(fingerprint, pin); paired.fulfill() }
            if case .check(let code) = event {
                let check = URL(fileURLWithPath: directory).appendingPathComponent("synthetic-check")
                do { try code.write(to: check, atomically: true, encoding: .utf8) }
                catch { XCTFail("Failed to publish synthetic check") }
            }
        }
        pair.start(host: "127.0.0.1", pin: pin, port: port)
        await fulfillment(of: [paired], timeout: 8)
        defer { pair.stop() }
        return (client, key, port, pin)
    }

    func testPythonFileChannel() async throws {
        let (client, key, port, _) = try await pairedFileChannel()
        let bad = PCFiles(host: "127.0.0.1", pin: String(repeating: "0", count: 64), identity: key, port: port)
        do { _ = try await bad.list(); XCTFail("Incorrect leaf accepted") }
        catch TransferError.identity {}
        let empty = try await client.list()
        XCTAssertTrue(empty.entries.isEmpty)
        for (name, content) in [("中文 空格.dat", Data((0..<151257).map { UInt8($0 % 251) })), ("empty.bin", Data())] {
            let url = folder.appendingPathComponent(name)
            try content.write(to: url)
            let first = try await client.upload(url)
            XCTAssertEqual(first, name)
            let second = try await client.upload(url)
            XCTAssertNotEqual(first, second)
            let copy = try await client.download(first, to: folder)
            XCTAssertNotEqual(first, copy)
            XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent(copy)), content)
            XCTAssertEqual(try Data(contentsOf: url), content)
        }
        let list = try await client.list()
        XCTAssertEqual(list.entries.count, 4)
        XCTAssertFalse(list.more)
        do { _ = try await client.download("../outside", to: folder); XCTFail() }
        catch TransferError.invalidName {}
    }

    @MainActor
    func testPythonFileRecovery() async throws {
        guard let path = ProcessInfo.processInfo.environment["HANDY_FILE_TEST_DIR"] else {
            throw XCTSkip("Run scripts/test_apple_loopback.py via pytest")
        }
        let (client, key, port, pin) = try await pairedFileChannel()
        let ready = expectation(description: "Desktop active")
        let moved = expectation(description: "Frame delivered during stalled download")
        let resumed = expectation(description: "Peer applied input after the final file operation")
        var sawCursor = false, sawRetry = false
        let desktop = PCConnection(host: "127.0.0.1", port: port, pin: pin, identity: key,
                                   mode: .desktop, pair: false) { event in
            switch event {
            case .frame(let frame):
                if frame.sequence == 1 { ready.fulfill() }
                if !sawCursor && frame.x == 13 && frame.y == 19 {
                    sawCursor = true
                    let marker = URL(fileURLWithPath: path).appendingPathComponent("input-frame")
                    do { try String(frame.sequence).write(to: marker, atomically: true, encoding: .utf8) }
                    catch { XCTFail("Could not signal the synthetic frame") }
                    moved.fulfill()
                }
                if !sawRetry && frame.x == 42 && frame.y == 32 {
                    sawRetry = true
                    resumed.fulfill()
                }
            case .closed(let reason): XCTFail(reason)
            default: break
            }
        }
        desktop.start()
        defer { desktop.stop() }
        await fulfillment(of: [ready], timeout: 5)
        let local = try XCTUnwrap(folder)
        let name = "并行.bin"
        let url = local.appendingPathComponent(name)
        let bytes = Data((0..<131073).map { UInt8($0 % 251) })
        try bytes.write(to: url)
        let cancelFirstChunk: FileProgress = { count, total in
            XCTAssertEqual(total, Int64(bytes.count))
            if count == 65536 { withUnsafeCurrentTask { $0?.cancel() } }
        }
        let upload = Task { try await client.upload(url, progress: cancelFirstChunk) }
        do { _ = try await upload.value; XCTFail("Cancelled upload succeeded") }
        catch is CancellationError {}
        let lastChunk = Task {
            try await client.upload(url) { count, total in
                if count == total { withUnsafeCurrentTask { $0?.cancel() } }
            }
        }
        do { _ = try await lastChunk.value; XCTFail("Payload completion was mistaken for a save") }
        catch is CancellationError {}
        let empty = try await client.list()
        XCTAssertTrue(empty.entries.isEmpty)
        let retry = try await client.upload(url)
        XCTAssertEqual(retry, name)
        let duplicate = try await client.upload(url)
        XCTAssertEqual(duplicate, "并行 (1).bin")

        // The synthetic server holds this download until input and its resulting frame ACK arrive.
        let original = Data("保留".utf8)
        try original.write(to: url)
        do {
            _ = try await client.download(name, to: local) { count, _ in
                if count == 65536 {
                    Task { @MainActor in
                        desktop.input(.key(65, true))
                        desktop.input(.key(65, false))
                        desktop.input(.text("传输中"))
                    }
                }
            }
            XCTFail("Truncated download succeeded")
        } catch TransferError.transport {}
        await fulfillment(of: [moved], timeout: 3)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: local.path), [name])
        let download = Task { try await client.download(name, to: local, progress: cancelFirstChunk) }
        do { _ = try await download.value; XCTFail("Cancelled download succeeded") }
        catch is CancellationError {}
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: local.path), [name])
        let copy = try await client.download(name, to: local)
        XCTAssertEqual(copy, "并行 (1).bin")
        XCTAssertEqual(try Data(contentsOf: local.appendingPathComponent(copy)), bytes)
        XCTAssertEqual(try Data(contentsOf: url), original)

        for file in ["回执.bin", "取消确认.bin", "空文件.bin", "异常.bin", "拒绝.bin"] {
            let source = local.appendingPathComponent(file)
            try (file == "空文件.bin" ? Data() : bytes).write(to: source)
            let task = Task { try await client.upload(source) }
            if file == "取消确认.bin" {
                let marker = URL(fileURLWithPath: path).appendingPathComponent("saved-wait")
                for _ in 0..<300 where !FileManager.default.fileExists(atPath: marker.path) {
                    try await Task.sleep(nanoseconds: 10_000_000)
                }
                task.cancel()
                XCTAssertTrue(FileManager.default.fileExists(atPath: marker.path))
            }
            do { _ = try await task.value; XCTFail("Missing or invalid confirmation reported success") }
            catch {
                if file == "拒绝.bin" {
                    XCTAssertEqual(error as? TransferError, .peer)
                } else {
                    XCTAssertEqual(error as? TransferError, .uploadUnconfirmed, file)
                }
            }
        }
        let page = try await client.list()
        XCTAssertEqual(Set(page.entries.map(\.name)), [name, duplicate, "回执.bin", "取消确认.bin", "空文件.bin", "异常.bin"])
        XCTAssertFalse(page.more)
        desktop.input(.text("重试完成"))
        // Teardown can retire queued input. Require a visible synthetic response before stopping.
        await fulfillment(of: [resumed], timeout: 4)
    }
}
