#if os(macOS)
import CryptoKit
import Foundation
import ImageIO
import Network
import UniformTypeIdentifiers

public struct HostPicture {
    public let image: CGImage
    public let cursor: CGPoint?
    public init(image: CGImage, cursor: CGPoint?) {
        self.image = image
        self.cursor = cursor
    }

    func packet(sequence: UInt32) throws -> Data {
        let w = image.width, h = image.height
        guard max(w, h) <= 4096, w * h <= 8_847_360 else { throw PCDecoder.Failure.header }
        for quality in [0.7, 0.45, 0.25] {
            let jpeg = NSMutableData()
            guard let destination = CGImageDestinationCreateWithData(jpeg, UTType.jpeg.identifier as CFString, 1, nil)
            else { throw PCDecoder.Failure.image }
            CGImageDestinationAddImage(destination, image,
                [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
            guard CGImageDestinationFinalize(destination) else { throw PCDecoder.Failure.image }
            guard jpeg.length + 19 <= 1_048_576 else { continue }
            var data = Data()
            func append<T: FixedWidthInteger>(_ value: T) {
                withUnsafeBytes(of: value.bigEndian) { data.append(contentsOf: $0) }
            }
            append(UInt32(jpeg.length + 20))
            data.append(contentsOf: [OfficeWire.Kind.visual.rawValue, 1, 3])
            append(sequence)
            append(UInt16(w))
            append(UInt16(h))
            let point = cursor.flatMap { CGRect(x: 0, y: 0, width: w, height: h).contains($0) ? $0 : nil }
            append(UInt16(point?.x ?? 0))
            append(UInt16(point?.y ?? 0))
            data.append(point == nil ? 0 : 1)
            append(UInt32(jpeg.length))
            data.append(jpeg as Data)
            return data
        }
        throw PCDecoder.Failure.image
    }
}

public enum MacHostEvent {
    case listening(UInt16), review(UUID, String, String), authorized, sharing, fileSessions(Int), disconnected, failed
}

/// Single viewer. The authorization expires when the local user stops the listener.
/// A new client cannot replace the approved public key during a sharing session.
@MainActor
public final class MacReceiver {
    public typealias Capture = () async throws -> HostPicture
    public typealias Input = (PCInput?) -> Void
    private let listener: NWListener
    private let host: String
    private let event: (MacHostEvent) -> Void
    private let capture: Capture
    private let input: Input
    private var allowed: String?
    private var active: NWConnection?
    private var pending: (UUID, String)?
    private let allowDisplay: Bool
    private let shared: TransferDirectory?
    private var fileSessions = 0
    private var incoming: [UUID: (link: NWConnection, operation: Task<Void, Never>)] = [:]
    private enum Stage { case review, config, stream, closing }
    private var stage = Stage.closing
    private var watchdog: Task<Void, Never>?
    private var work: Task<Void, Never>?
    private var sequence: UInt32 = 0
    private var acknowledged = false
    private var geometry: (Int, Int)?
    private var stopped = false
    private var windowStart: TimeInterval = 0
    private var messageCount = 0

    public init(identity: MacHostIdentity, loopback: Bool = false,
                sharedFolder: URL? = nil, allowDisplay: Bool = true,
                capture: @escaping Capture, input: @escaping Input,
                event: @escaping (MacHostEvent) -> Void) throws {
        guard allowDisplay || sharedFolder != nil else { throw TransferError.permission }
        shared = try sharedFolder.map(TransferDirectory.init)
        self.allowDisplay = allowDisplay
        self.host = identity.fingerprint
        self.capture = capture
        self.input = input
        self.event = event
        let tls = NWProtocolTLS.Options()
        guard let local = sec_identity_create(try identity.identity()) else { throw MacHostIdentity.Failure.credentials }
        sec_protocol_options_set_local_identity(tls.securityProtocolOptions, local)
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        let params = NWParameters(tls: tls, tcp: NWProtocolTCP.Options())
        if loopback { params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any) }
        listener = try NWListener(using: params, on: loopback ? .any : NWEndpoint.Port(rawValue: OfficeWire.port)!)
    }

    public func start() {
        listener.stateUpdateHandler = { [weak self] state in
            MainActor.assumeIsolated {
                guard let self, !self.stopped else { return }
                switch state {
                case .ready: if let port = self.listener.port { self.event(.listening(port.rawValue)) }
                case .failed: self.stop(); self.event(.failed)
                default: break
                }
            }
        }
        listener.newConnectionHandler = { [weak self] link in
            MainActor.assumeIsolated {
                guard let self, !self.stopped, self.incoming.count < 6 else { return link.cancel() }
                let id = UUID()
                let operation = Task { [weak self] in
                    guard let self else { return link.cancel() }
                    defer { self.incoming[id] = nil }
                    await self.accept(link)
                }
                self.incoming[id] = (link, operation)
            }
        }
        listener.start(queue: .main)
    }

    /// Independent challenges keep an in-progress transfer from taking over a viewer or its input.
    private func accept(_ link: NWConnection) async {
        guard !stopped, !Task.isCancelled else { return link.cancel() }
        let channel = PCStream(link)
        link.stateUpdateHandler = { [weak self, weak link] state in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link else { return }
                switch state {
                case .failed, .cancelled: self.close()
                default: break
                }
            }
        }
        link.start(queue: .main)
        var handedOff = false
        defer { if !handedOff { link.cancel() } }
        do {
            let nonce = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }.base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
                .replacingOccurrences(of: "=", with: "")
            try await channel.send(OfficeWire.message(["type": "hello", "host": host, "nonce": nonce]), timeout: 10)
            let data = try await channel.json(timeout: 10)
            let fields = try JSONDecoder().decode([String: String].self, from: data)
            guard Set(fields.keys) == ["type", "key", "signature", "codec", "name"] else {
                throw OfficeWire.Failure.invalidIdentity
            }
            let proof = try JSONDecoder().decode(PCProof.self, from: data)
            _ = try proof.verify(host: host, nonce: nonce)
            guard !stopped, !Task.isCancelled else { return }
            if proof.codec == .pair {
                guard active == nil, allowed == nil || allowed == proof.key else {
                    return try await channel.message(["type": "denied"])
                }
                let id = UUID()
                let check = try proof.checkCode()
                active = link
                pending = (id, proof.key)
                stage = .review
                timeout(90)
                event(.review(id, proof.name, check))
            } else {
                guard proof.key == allowed else { throw TransferError.permission }
                if proof.codec == .files, let shared {
                    fileSessions += 1
                    event(.fileSessions(fileSessions))
                    defer {
                        fileSessions -= 1
                        if !stopped { event(.fileSessions(fileSessions)) }
                    }
                    do { try await channel.serveFiles(shared) }
                    catch { try? await channel.message(["type": "error", "code": -7]) }
                    return
                }
                guard proof.codec == .desktop, allowDisplay else { throw TransferError.permission }
                guard active == nil else { return try await channel.message(["type": "error", "code": -3]) }
                active = link
                stage = .config
                timeout(10)
            }
            handedOff = true
            messageCount = 0
            read()
        } catch {
            try? await channel.message(["type": "error", "code": -2])
        }
    }

    public func stop() {
        stopped = true
        allowed = nil
        listener.cancel()
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        close()
    }

    private func close() {
        guard let link = active else { return }
        active = nil
        link.cancel()
        work?.cancel()
        watchdog?.cancel()
        pending = nil
        geometry = nil
        sequence = 0
        acknowledged = false
        input(nil)
        event(.disconnected)
    }

    private func timeout(_ seconds: UInt64) {
        watchdog?.cancel()
        watchdog = Task { [weak self] in
            try? await Task.sleep(nanoseconds: seconds * 1_000_000_000)
            if !Task.isCancelled { self?.close() }
        }
    }

    private func send(_ fields: [String: Any], final: Bool = false) {
        guard let data = try? OfficeWire.message(fields) else { return close() }
        if final { stage = .closing }
        active?.send(content: data, completion: .contentProcessed { [weak self, weak link = active] error in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link else { return }
                if final || error != nil { self.close() }
            }
        })
    }

    public func decide(_ id: UUID, allow: Bool) {
        guard stage == .review, let pending, pending.0 == id else { return }
        if allow { allowed = pending.1 }
        self.pending = nil
        send(["type": allow ? "paired" : "denied"], final: true)
        if allow { event(.authorized) }
    }

    private func read() {
        guard let link = active, stage != .closing else { return }
        link.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self, weak link] data, _, _, _ in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link else { return }
                guard let data, let header = try? OfficeWire.header(data), header.kind == .json else {
                    return self.close()
                }
                link.receive(minimumIncompleteLength: header.payloadBytes, maximumLength: header.payloadBytes) {
                    [weak self, weak link] body, _, _, _ in
                    MainActor.assumeIsolated {
                        guard let self, let link, self.active === link else { return }
                        guard let body, body.count == header.payloadBytes else { return self.close() }
                        do {
                            try self.handle(body)
                            self.read()
                        } catch {
                            self.send(["type": "error", "code": -1], final: true)
                        }
                    }
                }
            }
        }
    }

    private struct Request: Decodable {
        let type: String
        let sequence: UInt32?
        let x, y, dx, dy, button, vertical, horizontal, code: Int?
        let down, display, adapt, video: Bool?
        let text, role, strategy: String?
        let width, height, rate_kbps: Int?
    }

    private func handle(_ data: Data) throws {
        let invalid = MacHostIdentity.Failure.protocolError
        let now = ProcessInfo.processInfo.systemUptime
        if now - windowStart >= 1 { windowStart = now; messageCount = 0 }
        messageCount += 1
        guard messageCount <= 500 else { throw invalid }
        let r = try JSONDecoder().decode(Request.self, from: data)
        switch stage {
        case .config:
            guard r.type == "config", r.display == true, r.role == "display",
                  r.video != nil, r.adapt != nil, ["auto", "office", "video"].contains(r.strategy ?? ""),
                  [256,512,1024,2048,4096].contains(r.rate_kbps ?? 0),
                  (1...4096).contains(r.width ?? 0), (1...4096).contains(r.height ?? 0) else { throw invalid }
            stage = .stream
            event(.sharing)
            nextFrame()
        case .stream:
            if r.type == "stop" { return close() }
            if r.type == "pong" { return }
            if r.type == "ack" {
                guard geometry != nil, !acknowledged, r.sequence == sequence else { throw invalid }
                acknowledged = true
                timeout(15)
                nextFrame()
                return
            }
            guard let (w, h) = geometry, sequence != 0 else { throw invalid }
            switch r.type {
            case "move_abs", "pointer_button", "pointer_wheel":
                guard let x = r.x, let y = r.y, (0..<w).contains(x), (0..<h).contains(y) else { throw invalid }
                if r.type == "pointer_button" {
                    guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                    input(.click(x, y, b, down))
                } else {
                    if r.type == "pointer_wheel" {
                        guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                              Int16(exactly: h) != nil else { throw invalid }
                        input(.move(x, y))
                        input(.scroll(v, h))
                    } else { input(.move(x, y)) }
                }
            case "move":
                guard let dx = r.dx, let dy = r.dy, Int16(exactly: dx) != nil,
                      Int16(exactly: dy) != nil else { throw invalid }
                input(.relative(dx, dy))
            case "wheel":
                guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                      Int16(exactly: h) != nil else { throw invalid }
                input(.scroll(v, h))
            case "button":
                guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                input(.button(b, down))
            case "key":
                guard let code = r.code, (0...65535).contains(code), let down = r.down else { throw invalid }
                input(.key(code, down))
            case "text":
                guard let text = r.text else { throw invalid }
                _ = try PCInput.text(text).packet(.desktop)
                input(.text(text))
            default: throw invalid
            }
        case .review, .closing: throw invalid
        }
    }

    // Keep one JPEG in flight. A slow viewer never accumulates a queue of old captures.
    private func nextFrame() {
        let current = active
        work = Task { [weak self] in
            guard let self else { return }
            do {
                if self.sequence != 0 { try await Task.sleep(nanoseconds: 250_000_000) }
                let picture = try await self.capture()
                let number = self.sequence &+ 1
                let data = try await Task.detached { try picture.packet(sequence: number) }.value
                guard !Task.isCancelled, let current, self.active === current, self.stage == .stream else { return }
                let w = picture.image.width, h = picture.image.height
                if self.geometry == nil {
                    self.send(["type": "ready", "width": w, "height": h, "codec": "adaptive-v3",
                               "tile": 64, "fps_limit": 4])
                }
                if self.geometry?.0 != w || self.geometry?.1 != h {
                    self.geometry = (w, h)
                    self.send(["type": "state", "width": w, "height": h, "display": true,
                               "adapted": false, "reason": "disabled"])
                }
                self.sequence = number
                self.acknowledged = false
                current.send(content: data, completion: .contentProcessed { [weak self, weak current] error in
                    MainActor.assumeIsolated {
                        if let self, let current, self.active === current, error != nil { self.close() }
                    }
                })
                if number % 4 == 0 { self.send(["type": "ping"]) }
            } catch {
                if !Task.isCancelled && self.active === current { self.close() }
            }
        }
    }
}
#endif
