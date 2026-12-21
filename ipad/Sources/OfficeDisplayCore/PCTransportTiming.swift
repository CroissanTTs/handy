import Foundation
import Network

struct PCNetworkReport: Sendable {
    let rtt, duration: TimeInterval
    let received, sent: UInt64
}

/// Bytes per second, as measured by Network.framework for the last
/// completed desktop/input interval. Excludes independent file transfers.
public struct PCTransportRates: Sendable {
    public let received, sent: Double
}

/// Last transport samples from this attempt. No host, interface or payload is retained.
public struct PCTransportTiming: Sendable {
    public private(set) var primaryMS: Double?
    private var primaryTime: TimeInterval?
    public var primaryExpiry: TimeInterval? { primaryTime.map { $0 + 3 } }

    /// Allow for async delivery on the existing one-second traffic meter.
    /// A secondary-input report cannot refresh the desktop indicator.
    public func livePrimaryMS(at now: TimeInterval) -> Double? {
        guard let primaryTime, now >= primaryTime, now - primaryTime < 3 else { return nil }
        return primaryMS
    }

    public func signalBars(at now: TimeInterval) -> Int {
        guard let ms = livePrimaryMS(at: now) else { return 0 }
        switch ms {
        case ..<30: return 4
        case ..<60: return 3
        case ..<120: return 2
        default: return 1
        }
    }
    public private(set) var inputMS: Double?
    private(set) var reports = 0
    public private(set) var rates: PCTransportRates?
    private var interval: UInt64 = 0
    private var split = false
    private var primary, secondary: PCNetworkReport?

    mutating func begin(split: Bool) -> UInt64 {
        if primary == nil || (self.split && secondary == nil) { rates = nil }
        interval &+= 1
        self.split = split
        primary = nil
        secondary = nil
        return interval
    }

    mutating func idle() {
        primaryTime = nil
        _ = begin(split: false)
        rates = nil
    }

    mutating func add(_ sample: PCNetworkReport, input: Bool, interval: UInt64) {
        guard self.interval == interval, !input || split else { return }
        record(seconds: sample.rtt, input: input)
        if input { secondary = sample } else { primary = sample }
        guard let primary, !split || secondary != nil else { return }
        rates = nil
        let parts = [primary, secondary].compactMap { $0 }
        // A delayed callback may cover multiple sampling intervals. Never
        // combine that average with a fresh one-second report on the other lane.
        guard parts.allSatisfy({ $0.duration.isFinite && $0.duration > 0 &&
            abs($0.duration - primary.duration) <= 0.05 }) else { return }
        let down = parts.reduce(0.0) { $0 + Double($1.received) / $1.duration }
        let up = parts.reduce(0.0) { $0 + Double($1.sent) / $1.duration }
        guard down.isFinite, up.isFinite, down > 0 || up > 0 else { return }
        rates = PCTransportRates(received: down, sent: up)
    }

    mutating func record(seconds: TimeInterval, input: Bool,
                         at now: TimeInterval = ProcessInfo.processInfo.systemUptime) {
        let ms = seconds * 1000
        let sample = ms.isFinite && ms > 0 ? ms : nil
        if input {
            inputMS = sample
        } else {
            // Android DesktopTiming treats values above 120 seconds as invalid.
            // The one-bar threshold is 120 milliseconds, independent of this limit.
            primaryMS = seconds <= 120 ? sample : nil
            primaryTime = primaryMS != nil && now.isFinite ? now : nil
        }
        reports += 1
    }
}

/// One report per negotiated stream. The session's existing rate sampler owns
/// the cadence. No extra packets, network connections or timers are created.
final class PCTransportMeter {
    private var pending: NWConnection.PendingDataTransferReport?
    private var collecting = false

    func begin(_ connection: NWConnection?) {
        if pending == nil { pending = connection?.startDataTransferReport() }
    }

    func discard() { pending = nil }

    func collect(_ connection: NWConnection?, queue: DispatchQueue, receive: @escaping (PCNetworkReport) -> Void) {
        guard let connection, !collecting, let prior = pending else { return }
        collecting = true
        pending = connection.startDataTransferReport()
        prior.collect(queue: queue) { [weak self] report in
            guard let self else { return }
            self.collecting = false
            let path = report.aggregatePathReport
            receive(PCNetworkReport(rtt: path.transportSmoothedRTT, duration: report.duration,
                                    received: path.receivedTransportByteCount, sent: path.sentTransportByteCount))
        }
    }
}
