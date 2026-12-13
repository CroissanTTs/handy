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
        for name in ["文件 01.txt", "CONtext.md", "资料 😀.png", String(repeating: "x", count: 255)] {
            XCTAssertNoThrow(try PCFileEntry(name, size: 0), name)
        }
        XCTAssertThrowsError(try PCFileEntry("x", size: -1))
    }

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

    func testPythonFileChannel() async throws {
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
    #endif
}
