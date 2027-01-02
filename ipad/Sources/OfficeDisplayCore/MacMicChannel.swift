#if os(macOS)
import Foundation
import Network

/// Only the built-in Core Audio implementation is constructible outside this module.
public final class MacMicDevice: Sendable {
    let open: @Sendable () throws -> MacMicOutput
    init(_ open: @escaping @Sendable () throws -> MacMicOutput) { self.open = open }
}

protocol MacMicOutput: AnyObject, Sendable {
    func begin() throws
    func append(_ pcm: [Float]) throws
    func end()
}

/// Keep decoder and HAL calls off the UI, desktop and realtime input queues.
private actor MacMicWriter {
    private var decoder: PCMicDecoder?
    private var output: MacMicOutput?

    func open(_ device: MacMicDevice) throws {
        let decoder = try PCMicDecoder()
        let sink = try device.open()
        try sink.begin()
        output = sink
        self.decoder = decoder
    }

    func decode(_ packet: Data) throws -> [Float] {
        guard let decoder else { throw PCMicWire.Failure.unavailable }
        return try decoder.decode(packet)
    }

    func write(_ samples: [Float], received: ContinuousClock.Instant, permission: MacMicLease) throws {
        guard let output, permission.valid, received.duration(to: .now) <= .milliseconds(60) else {
            throw PCMicWire.Failure.stale
        }
        try output.append(samples)
    }

    func close() {
        output?.end()
        output = nil
        decoder = nil
    }
}

private final class MacMicLease: @unchecked Sendable {
    private let lock = NSLock()
    private var revoked = false
    var valid: Bool { lock.withLock { !revoked } }
    func revoke() { lock.withLock { revoked = true } }
}

@MainActor
final class MacMicChannel {
    private let stream: PCStream
    private let current: () -> Bool
    private let writer = MacMicWriter()
    private let permission = MacMicLease()

    init(stream: PCStream, current: @escaping () -> Bool) {
        self.stream = stream
        self.current = current
    }

    private func check() throws {
        guard permission.valid, current(), !Task.isCancelled else { throw PCMicWire.Failure.unavailable }
    }

    func serve(_ device: MacMicDevice, started: () -> Void) async {
        var clock = PCMicClock()
        do {
            try check()
            try await writer.open(device)
            try check()
            try await stream.send(OfficeWire.message(["type": "mic_ready"]), timeout: 3)
            try check()
            started()
            var first = true
            while true {
                let size = try PCMicWire.payloadSize(await stream.read(5, timeout: first ? 3 : 1))
                let body = try PCMicWire.decodeBody(await stream.read(size, timeout: 1))
                try check()
                first = false
                let received = ContinuousClock.now
                if try clock.accept(body.sequence, now: ProcessInfo.processInfo.systemUptime) {
                    let samples = try await writer.decode(body.packet)
                    try check()
                    try await writer.write(samples, received: received, permission: permission)
                }
                try check()
                try await stream.send(PCMicWire.ack(body.sequence), timeout: 1)
            }
        } catch {
            // Never propagate a microphone protocol, conversion or device failure to the desktop.
            close()
            await writer.close()
        }
    }

    func close() {
        guard permission.valid else { return }
        permission.revoke()
        stream.link.forceCancel()
        Task { await writer.close() }
    }
}
#endif
