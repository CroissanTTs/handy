import Foundation
@testable import OfficeDisplayCore

/// A deterministic five-step host for both the hidden UIKit pass and XCUITest.
/// Nothing is paired, saved or read. Duplicate refreshes fail the next step.
final class FileFixture: DeviceFileBrowserClient {
    let browser = true
    var visits = 0
    func browse(_ location: PCFileLocation?, offset: Int, requiringDevice: Bool) async throws -> PCFileListing {
        visits += 1
        guard offset == 0 else { throw TransferError.protocolViolation }
        let root = try PCFileLocation(root: "V", label: "只读合成磁盘", writable: false)
        switch visits {
        case 2 where location == nil && !requiringDevice:
            return PCFileListing(location: nil, page: PCFilePage(entries: [PCFileEntry(root: root)], more: false),
                                 device: true, deviceWritable: false, writable: false)
        case 3 where location == root && requiringDevice:
            let sample = try PCFileEntry("样本.bin", size: 7)
            return PCFileListing(location: root, page: PCFilePage(entries: [sample], more: false),
                                 device: true, deviceWritable: false, writable: false)
        case 4 where location == root && requiringDevice:
            throw TransferError.permission
        case 1, 5:
            guard location == nil && !requiringDevice else { throw TransferError.protocolViolation }
        default: throw TransferError.protocolViolation
        }
        let folder = try PCFileLocation(root: "transfer", label: "传输目录", writable: true)
        let files = try ["合成目录", "很长的文件名称-中英文混合-001.bin", "样本.bin"].enumerated().map {
            try PCFileEntry($0.element, size: 0, directory: $0.offset == 0)
        }
        return PCFileListing(location: folder, page: PCFilePage(entries: files, more: false),
                             device: false, deviceWritable: false, writable: true)
    }
    func list(offset: Int) async throws -> PCFilePage { throw TransferError.permission }
    func upload(_ url: URL, in location: PCFileLocation, progress: @escaping FileProgress) async throws -> String {
        throw TransferError.permission
    }
    func upload(_ url: URL, progress: @escaping FileProgress) async throws -> String { throw TransferError.permission }
    func download(_ item: PCDownload, to folder: URL, progress: @escaping FileProgress) async throws -> String {
        throw TransferError.permission
    }
}
