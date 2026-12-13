#if os(macOS)
import Darwin
import Foundation

/// Shared by the application and the local reader. Two fixed labels are the entire payload.
/// The reader only accepts a recent snapshot while its publisher holds the exclusive lock.
struct MacCheckSummary: Equatable {
    enum Stage: String {
        case notStarted, opening, waiting, dns, unreachable, restricted, refused
        case tcpReady, tls, beforeCertificate, certificateRejected, certificateSeen, hello, helloOK
    }

    let plain: Stage
    let secure: Stage
    static let lifetime: TimeInterval = 30 * 60

    private var bytes: [UInt8] { Array("v1 \(plain.rawValue) \(secure.rawValue)".utf8) }

    private static func file(for pid: pid_t) -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("HandyCheck-\(pid).status")
    }

    static func read(pid: pid_t, now: Date = Date()) -> Self? {
        guard pid > 0 else { return nil }
        let fd = open(file(for: pid).path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard fd >= 0 else { return nil }
        defer { close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_uid == getuid(), info.st_nlink == 1,
              (info.st_mode & S_IFMT) == S_IFREG, info.st_mode & 0o777 == 0o600,
              (1...64).contains(info.st_size),
              flock(fd, LOCK_SH | LOCK_NB) == -1, errno == EWOULDBLOCK else { return nil }
        let age = now.timeIntervalSince1970 - TimeInterval(info.st_mtimespec.tv_sec)
        guard age >= 0, age < lifetime else { return nil }
        var bytes = [UInt8](repeating: 0, count: Int(info.st_size))
        guard Darwin.read(fd, &bytes, bytes.count) == bytes.count else { return nil }
        let parts = String(decoding: bytes, as: UTF8.self).split(separator: " ")
        guard parts.count == 3, let first = Stage(rawValue: String(parts[1])),
              let second = Stage(rawValue: String(parts[2])) else { return nil }
        let value = Self(plain: first, secure: second)
        return value.bytes == bytes ? value : nil
    }

    final class Publication {
        private let descriptor: Int32
        private let path: String

        init?(_ summary: MacCheckSummary) {
            let path = MacCheckSummary.file(for: getpid()).path
            let fd = open(path, O_CREAT | O_EXCL | O_EXLOCK | O_NOFOLLOW | O_NONBLOCK | O_WRONLY | O_CLOEXEC, 0o600)
            guard fd >= 0 else { return nil }
            let bytes = summary.bytes
            guard Darwin.write(fd, bytes, bytes.count) == bytes.count else {
                unlink(path)
                close(fd)
                return nil
            }
            self.path = path
            descriptor = fd
        }

        deinit {
            unlink(path)
            close(descriptor)
        }
    }
}
#endif
