import Foundation
import Network

/// Last transport samples from this attempt. No host, interface or payload is retained.
public struct PCTransportTiming: Sendable {
    public private(set) var primaryMS: Double?
    public private(set) var inputMS: Double?
    private(set) var reports = 0

    mutating func record(seconds: TimeInterval, input: Bool) {
        let ms = seconds * 1000
        let sample = ms.isFinite && ms > 0 ? ms : nil
        if input { inputMS = sample } else { primaryMS = sample }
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

    func collect(_ connection: NWConnection?, queue: DispatchQueue, receive: @escaping (TimeInterval) -> Void) {
        guard let connection, !collecting, let prior = pending else { return }
        collecting = true
        pending = connection.startDataTransferReport()
        prior.collect(queue: queue) { [weak self] report in
            guard let self else { return }
            self.collecting = false
            receive(report.aggregatePathReport.transportSmoothedRTT)
        }
    }
}
