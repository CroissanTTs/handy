import CryptoKit
import Foundation
import Network

public enum PCMicrophoneStatus: Equatable, Sendable {
    case muted, starting, live, denied, interrupted
    public var active: Bool { self == .starting || self == .live }
}

enum PCMicPermission: Error { case denied }

/// A new object owns each explicit activation. It can never dial again after being closed.
@MainActor
final class PCMicChannel {
    private let input: PCMicInput
    private let buffer = PCMicBuffer()
    private var stream: PCStream?
    private var pump: Task<Void, Never>?
    private var closed = false
    private var window = PCMicWindow()
    private let current: () -> Bool
    private let status: (PCMicrophoneStatus) -> Void

    init(input: PCMicInput, current: @escaping () -> Bool, status: @escaping (PCMicrophoneStatus) -> Void) {
        self.input = input
        self.current = current
        self.status = status
    }

    private func check() throws {
        guard !closed, !Task.isCancelled, current() else { throw PCMicWire.Failure.unavailable }
    }

    func connect(host: String, port: NWEndpoint.Port, pin: String, preference: PCPathPreference,
                 parent: String, key: Curve25519.Signing.PrivateKey, validate: () -> Bool) async {
        do {
            try check()
            try await input.authorize()
            try check()
            guard validate() else { throw PCMicWire.Failure.unavailable }
            let queue = DispatchQueue(label: "handy.mic.uplink", qos: .userInitiated)
            let trust = PCLeafCheck()
            let link = PCTransport.client(host: host, port: port, pin: pin, split: true,
                                          preference: preference, queue: queue) { trust.verify($0) }
            let stream = PCStream(link)
            self.stream = stream
            link.start(queue: queue)
            let hello = try await stream.json(timeout: 6)
            try check()
            guard trust.verified, PCTransport.isSplit(link) else { throw PCMicWire.Failure.invalid }
            let nonce = try OfficeWire.validatedHello(hello, fingerprint: pin)
            let proof = try PCProof(identity: key, host: pin, nonce: nonce, channel: .microphone,
                                    name: PCProof.appleName, session: parent)
            try await stream.send(OfficeWire.jsonPacket(proof), timeout: 6)
            let header = try OfficeWire.header(await stream.read(5, timeout: 6))
            guard header.kind == .json, header.payloadBytes <= 128,
                  let message = try JSONSerialization.jsonObject(with: await stream.read(header.payloadBytes, timeout: 3))
                    as? [String: String], message == ["type": "mic_ready"] else {
                throw PCMicWire.Failure.unavailable
            }
            try check()
            guard validate() else { throw PCMicWire.Failure.unavailable }
            try input.start(into: buffer) { [weak self] in self?.close(.interrupted) }
            try check()
            status(.live)
            pump = Task { [weak self, buffer] in
                do {
                    try await Self.encode(buffer) { [weak self] frame, captured in
                        try self?.send(frame, captured: captured)
                    }
                } catch { self?.close(.interrupted) }
            }
            while !closed {
                // The reader owns PCStream's deadline. Writes never reset the receipt timer.
                let number = try PCMicWire.decodeAck(await stream.read(9, timeout: 2))
                try check()
                try window.confirm(number)
            }
        } catch PCMicPermission.denied { close(.denied) }
        catch { close(.interrupted) }
    }

    private struct Encoded: Sendable {
        let sequence: UInt32
        let packet: Data
    }

    nonisolated private static func encode(_ buffer: PCMicBuffer,
        submit: @MainActor (Encoded, DispatchTime) throws -> Void) async throws {
        let encoder = try PCMicEncoder()
        var first: UInt32?
        for await _ in buffer.frames {
            try Task.checkCancellation()
            while let frame = buffer.take() {
                if first == nil { first = frame.number }
                guard let first, frame.number >= first else { throw PCMicWire.Failure.stale }
                let result = Encoded(sequence: frame.number - first, packet: try encoder.encode(frame.samples))
                try await submit(result, frame.captured)
            }
        }
    }

    private func send(_ frame: Encoded, captured: DispatchTime) throws {
        try check()
        guard let stream, DispatchTime.now() <= captured + .milliseconds(60) else {
            throw PCMicWire.Failure.stale
        }
        guard try window.admit(frame.sequence) else { return }
        let packet = try PCMicWire.frame(frame.sequence, packet: frame.packet)
        stream.link.send(content: packet, completion: .contentProcessed { [weak self] error in
            if error != nil { Task { @MainActor in self?.close(.interrupted) } }
        })
    }

    func close(_ reason: PCMicrophoneStatus = .muted) {
        guard !closed else { return }
        closed = true
        buffer.close()
        stream?.link.forceCancel()
        stream = nil
        pump?.cancel()
        pump = nil
        input.stop()
        status(reason)
    }
}
