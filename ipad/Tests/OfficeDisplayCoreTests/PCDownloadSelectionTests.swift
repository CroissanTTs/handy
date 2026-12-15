import XCTest
@testable import OfficeDisplayCore

final class PCDownloadSelectionTests: XCTestCase {
    func testIdentityUsesTheExactPathAndRootNotDisplayOrCanonicalEquivalence() throws {
        let root = try PCFileLocation(root: "V", label: "卷", writable: true)
        let second = try PCFileLocation(root: "R", label: "卷", writable: false)
        let same = try PCFileLocation(root: "V", label: "卷二", writable: false)
        let file = try PCFileEntry("同名.txt", size: 7)
        var selection = PCDownloadSelection()
        for folder in [root, second, try root.child("é"), try root.child("e\u{301}")] {
            selection.toggle(file, at: folder)
        }
        selection.toggle(file, at: nil)
        XCTAssertEqual(selection.items.count, 5)
        XCTAssertEqual(Set(selection.items.map(\.id)).count, 5)
        XCTAssertTrue(selection.contains(file, at: same))
        selection.toggle(file, at: same)
        XCTAssertEqual(selection.items.count, 4)
        XCTAssertFalse(selection.contains(file, at: root))
        XCTAssertTrue(selection.contains(file, at: second))
        XCTAssertTrue(selection.contains(file, at: nil))
        XCTAssertEqual(selection.items.map(\.entry.name), Array(repeating: "同名.txt", count: 4))
    }

    func testPageActionsIgnoreDirectoriesRespectOtherFoldersAndRemainInSelectionOrder() throws {
        let root = try PCFileLocation(root: "transfer", label: "传输目录", writable: false)
        let folder = try root.child("folder")
        let dir = try PCFileEntry("子目录", size: 0, directory: true)
        let volume = PCFileEntry(root: root)
        let first = try (0..<64).map { try PCFileEntry("\($0)", size: Int64($0)) }
        let next = try PCFileEntry("64", size: 64)
        var selection = PCDownloadSelection()
        selection.toggle(dir, at: root)
        selection.togglePage([dir, volume], at: nil)
        XCTAssertTrue(selection.items.isEmpty)
        XCTAssertFalse(selection.includesPage([dir, volume], at: nil))
        selection.toggle(next, at: root)
        selection.toggle(first[2], at: root)
        XCTAssertFalse(selection.includesPage(first, at: root))
        selection.togglePage(first, at: root)
        selection.togglePage([first[2], dir, next], at: folder)
        XCTAssertTrue(selection.includesPage(first, at: root))
        XCTAssertTrue(selection.includesPage([dir, next], at: folder))
        XCTAssertEqual(selection.items.count, 67)
        XCTAssertEqual(selection.items.prefix(4).map(\.entry.name), ["64", "2", "0", "1"])
        selection.togglePage(first, at: root)
        XCTAssertEqual(selection.items.map(\.entry.name), ["64", "2", "64"])
        XCTAssertEqual(selection.items.map(\.location), [root, folder, folder])
        selection.remove(id: selection.items[1].id)
        XCTAssertEqual(selection.items.map(\.entry.name), ["64", "64"])
        XCTAssertFalse(selection.contains(first[2], at: folder))
    }

    func testDownloadRequiresTheByteCountShownInTheListing() throws {
        let original = try PCFileEntry("a.bin", size: 103)
        let item = try XCTUnwrap(PCDownload(original, at: nil))
        try item.checkSize(103)
        XCTAssertThrowsError(try item.checkSize(101)) { XCTAssertEqual($0 as? TransferError, .modified) }
        XCTAssertThrowsError(try item.checkSize(Int64.max)) { XCTAssertEqual($0 as? TransferError, .modified) }
        XCTAssertNil(PCDownload(try PCFileEntry("目录", size: 0, directory: true), at: nil))
        try XCTUnwrap(PCDownload(PCFileEntry("空文件", size: 0), at: nil)).checkSize(0)
    }
}
