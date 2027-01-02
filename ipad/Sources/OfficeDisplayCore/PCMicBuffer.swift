import Foundation

@MainActor
protocol PCMicInput: AnyObject {
    func authorize() async throws
    func start(into buffer: PCMicBuffer, interrupted: @escaping () -> Void) throws
    func stop()
}

/// The audio render callback may only copy into preallocated storage and signal the worker.
/// Retain the newest callback, including two packet boundaries in the same hardware block.
final class PCMicBuffer: @unchecked Sendable {
    struct Frame {
        let number: UInt32
        let samples: [Float]
        let captured: DispatchTime
    }

    private let lock = NSLock()
    private var filling = [Float](), complete = [Float](), preceding = [Float]()
    private var position = 0
    private var sequence: UInt32 = 0
    private var last: DispatchTime?
    private var paired = false
    private var closed = false
    private let signal = DispatchSource.makeUserDataAddSource(queue: .global(qos: .userInitiated))
    let frames: AsyncStream<Void>
    private let events: AsyncStream<Void>.Continuation

    init() {
        (frames, events) = AsyncStream.makeStream(of: Void.self, bufferingPolicy: .bufferingNewest(1))
        signal.setEventHandler { [events] in events.yield(()) }
        signal.resume()
    }

    deinit { close() }

    func configure(rate: Double) throws {
        guard (8_000...192_000).contains(rate), rate.truncatingRemainder(dividingBy: 50) == 0 else {
            throw PCMicWire.Failure.unavailable
        }
        try lock.withLock {
            guard !closed, filling.isEmpty else { throw PCMicWire.Failure.unavailable }
            let count = Int(rate / 50)
            filling = Array(repeating: 0, count: count)
            complete = Array(repeating: 0, count: count)
            preceding = Array(repeating: 0, count: count)
        }
    }

    func append(_ samples: UnsafeBufferPointer<Float>) {
        guard let source = samples.baseAddress, !samples.isEmpty, lock.try() else { return }
        defer { lock.unlock() }
        guard !closed, !filling.isEmpty, samples.count <= filling.count * 6 else { return }
        var offset = 0
        var completedHere = false
        let arrival = DispatchTime.now()
        while offset < samples.count {
            let n = min(filling.count - position, samples.count - offset)
            filling.withUnsafeMutableBufferPointer {
                $0.baseAddress!.advanced(by: position).update(from: source.advanced(by: offset), count: n)
            }
            position += n
            offset += n
            if position == filling.count {
                paired = completedHere
                if paired { swap(&preceding, &complete) }
                swap(&filling, &complete)
                position = 0
                sequence &+= 1
                last = arrival - .nanoseconds((samples.count - offset) * 20_000_000 / filling.count)
                completedHere = true
            }
        }
        if completedHere { signal.add(data: 1) }
    }

    func take() -> Frame? {
        let raw: (UInt32, [Float], DispatchTime)? = lock.withLock {
            guard !closed, let captured = last else { return nil }
            if paired {
                paired = false
                let earlier = captured - .milliseconds(20)
                if DispatchTime.now() <= earlier + .milliseconds(60) {
                    return preceding.withUnsafeBufferPointer { (sequence &- 2, Array($0), earlier) }
                }
            }
            last = nil
            guard DispatchTime.now() <= captured + .milliseconds(60) else { return nil }
            // Copy here, never trigger copy-on-write on the realtime thread.
            return complete.withUnsafeBufferPointer { (sequence &- 1, Array($0), captured) }
        }
        guard let (number, samples, captured) = raw else { return nil }
        return Frame(number: number, samples: Self.mono48k(samples), captured: captured)
    }

    private static func mono48k(_ samples: [Float]) -> [Float] {
        func clean(_ v: Float) -> Float { v.isFinite ? min(1, max(-1, v)) : 0 }
        let n = PCMicWire.samples
        if samples.count == n { return samples.map(clean) }
        // A full 20 ms of hardware samples gives an integral frame, also at 44.1 kHz.
        // Integrate source intervals on decimation to avoid picking a single aliased sample.
        let ratio = Double(samples.count) / Double(n)
        return (0..<n).map { i in
            let from = Double(i) * ratio
            let index = Int(from)
            if ratio <= 1 {
                let a = clean(samples[index]), b = clean(samples[min(index + 1, samples.count - 1)])
                return a + (b - a) * Float(from - Double(index))
            }
            let to = Double(i + 1) * ratio
            var value: Double = 0
            for k in index..<min(samples.count, Int(to.rounded(.up))) {
                let weight = min(to, Double(k + 1)) - max(from, Double(k))
                value += Double(clean(samples[k])) * weight
            }
            return Float(value / ratio)
        }
    }

    func close() {
        lock.withLock {
            closed = true
            last = nil
            filling.removeAll()
            complete.removeAll()
            preceding.removeAll()
        }
        signal.cancel()
        events.finish()
    }
}
