#if os(macOS)
import Foundation

/// Durable, host-bound primary grants. A name is only a local label. An
/// address, a discovery result or the name-exchange database cannot grant access.
@MainActor
public final class MacPairings {
    public enum Failure: Error { case changed, invalid, full }

    public struct Peer: Codable, Equatable, Identifiable {
        public let id: String
        public let name: String
        public let display, input: Bool
        // Before 57 these fields didn't exist. Some later builds omitted
        // an all-false set too. Only full desktop grants with a missing
        // object qualify for the owner's legacy policy.
        fileprivate struct ExtraAccess: Codable, Equatable {
            let deviceFiles, fileWrite, clipboard: Bool
        }
        fileprivate let access: ExtraAccess?
        public var followsHostScope: Bool { access == nil && display && input }
        // Upper bounds only. MacReceiver always intersects these with the
        // current listener, never with an ephemeral folder or guest grant.
        public var deviceFiles: Bool { access?.deviceFiles ?? followsHostScope }
        public var fileWrite: Bool { access?.fileWrite ?? followsHostScope }
        public var clipboard: Bool { access?.clipboard ?? followsHostScope }

        fileprivate init(id: String, name: String, display: Bool, input: Bool, access: ExtraAccess) {
            self.id = id
            self.name = name
            self.display = display
            self.input = input
            self.access = access
        }

        public init(from decoder: Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            id = try values.decode(String.self, forKey: .id)
            name = try values.decode(String.self, forKey: .name)
            display = try values.decode(Bool.self, forKey: .display)
            input = try values.decode(Bool.self, forKey: .input)
            // An explicit null or malformed object is not a legacy record.
            access = values.contains(.access) ? try values.decode(ExtraAccess.self, forKey: .access) : nil
        }
    }

    private struct Record: Codable {
        let version: Int
        let host: String
        let peers: [Peer]
    }

    let host: String
    public private(set) var peers: [Peer]
    private var original: Data?
    private let replace: (Data?, Data) throws -> Void

    public init(host: String, data: Data?, replace: @escaping (Data?, Data) throws -> Void) throws {
        guard Self.validKey(host) else { throw Failure.invalid }
        if let data {
            guard data.count <= 65_536,
                  let record = try? JSONDecoder().decode(Record.self, from: data),
                  record.version == 1, record.host == host, record.peers.count <= 64,
                  Set(record.peers.map(\.id)).count == record.peers.count,
                  record.peers.allSatisfy(Self.valid) else { throw Failure.invalid }
            peers = record.peers
        } else {
            peers = []
        }
        self.host = host
        original = data
        self.replace = replace
    }

    private static func validKey(_ key: String) -> Bool {
        key.utf8.count == 64 && key.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    private static func valid(_ peer: Peer) -> Bool {
        validKey(peer.id) && PCProof.validName(peer.name) && (peer.display || peer.input)
            && (!peer.clipboard || (peer.display && peer.input))
            && (!peer.fileWrite || peer.deviceFiles)
    }

    func peer(_ key: String) -> Peer? { peers.first { $0.id == key } }

    // Only a local primary review or explicit edit can widen a grant. A
    // selected folder, temporary guest or companion is never stored here.
    func remember(key: String, name: String, display: Bool, input: Bool,
                  deviceFiles: Bool = false, fileWrite: Bool = false, clipboard: Bool = false) throws {
        // Persist even an all-off edit. Never turn an explicit denial back
        // into an ambiguous pre-permissions record on the next launch.
        let extras = Peer.ExtraAccess(deviceFiles: deviceFiles, fileWrite: fileWrite, clipboard: clipboard)
        let peer = Peer(id: key, name: name, display: display, input: input, access: extras)
        guard Self.valid(peer) else { throw Failure.invalid }
        let remaining = peers.filter { $0.id != key }
        guard remaining.count < 64 else { throw Failure.full }
        try commit(remaining + [peer])
    }

    public func remove(_ key: String) throws {
        guard peer(key) != nil else { throw Failure.changed }
        try commit(peers.filter { $0.id != key })
    }

    private func commit(_ next: [Peer]) throws {
        let bytes = try JSONEncoder().encode(Record(version: 1, host: host, peers: next))
        try replace(original, bytes)
        original = bytes
        peers = next
    }
}
#endif
