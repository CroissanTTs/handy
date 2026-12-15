import Foundation

/// Result of a single local review. It cannot authorize a file operation.
/// Only a new signed files-v2 connection supplies the effective scope.
public enum PCDiskAccess: Equatable, Sendable {
    case granted(writable: Bool)
    case denied, busy, expired, unsupported
}

struct PCDiskReview {
    private struct Reply: Decodable {
        let type: String
        let result, message: String?
        let writable: Bool?
        let code: Int?
    }

    let deadline: DispatchTime
    private let mayWrite: Bool
    private var remaining = 120

    init(writable: Bool, alreadyWritable: Bool, now: DispatchTime = .now()) {
        // The Windows host allows 60 seconds for a local decision. Include
        // five seconds for delivery. Heartbeats never renew this deadline.
        deadline = now + .seconds(65)
        mayWrite = writable || alreadyWritable
    }

    static func request(writable: Bool) throws -> Data {
        try OfficeWire.message(["type": "request_access", "writable": writable])
    }

    mutating func accept(_ data: Data, at now: DispatchTime = .now()) throws -> PCDiskAccess? {
        guard remaining > 0 else { throw TransferError.protocolViolation }
        let budget = remaining - 1
        remaining = 0
        guard now < deadline else { throw TransferError.timeout }
        guard let reply = try? JSONDecoder().decode(Reply.self, from: data),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else { throw TransferError.protocolViolation }
        let keys = Set(object.keys)
        switch reply.type {
        case "waiting" where keys == ["type"]:
            guard budget > 0 else { throw TransferError.timeout }
            remaining = budget
            return nil
        case "error" where keys == ["type", "code"] || keys == ["type", "code", "message"]:
            guard let code = reply.code, code < 0 else { throw TransferError.protocolViolation }
            if code == -2 || code == -4 { throw TransferError.permission }
            if code == -7 && reply.message == "invalid_request" { return .unsupported }
            throw TransferError.peer
        case "access" where keys == ["type", "result", "writable"]:
            guard let writable = reply.writable, !writable || (mayWrite && reply.result == "granted")
            else { throw TransferError.protocolViolation }
            switch reply.result {
            case "granted": return .granted(writable: writable)
            case "denied": return .denied
            case "expired": return .expired
            case "busy": return .busy
            default: throw TransferError.protocolViolation
            }
        default: throw TransferError.protocolViolation
        }
    }
}
