import Foundation

/// One completed interval on the desktop or controller channel. Byte counts include
/// Handy framing, excluding transport overhead and the separate file connection.
public struct PCSessionRates: Sendable {
    public let interval: TimeInterval
    public let receivedBytes, sentBytes, mediaBytes: Int
    public let decodedFrames, acceptedFrames: Int

    public var receivedBytesPerSecond: Double { Double(receivedBytes) / interval }
    public var sentBytesPerSecond: Double { Double(sentBytes) / interval }
    public var mediaBytesPerSecond: Double { Double(mediaBytes) / interval }
    public var decodedFPS: Double { Double(decodedFrames) / interval }
    /// Complete frames accepted by the UI callback, independent of screen refresh.
    public var acceptedFPS: Double { Double(acceptedFrames) / interval }
    public var isIdle: Bool {
        receivedBytes == 0 && sentBytes == 0 && mediaBytes == 0 && decodedFrames == 0 && acceptedFrames == 0
    }
}

/// Each PCSession owns a fresh meter. Only keep the starting counters, never frame data.
struct PCSessionRateMeter {
    private struct Snapshot {
        let time: TimeInterval
        let received, sent, media, decoded, accepted: Int

        init(_ metrics: PCMetrics, accepted: Int, at time: TimeInterval) {
            self.time = time
            received = metrics.received
            sent = metrics.sent
            media = metrics.mediaReceived
            decoded = metrics.frames
            self.accepted = accepted
        }
    }

    private var start: Snapshot?
    var active: Bool { start != nil }

    mutating func begin(_ metrics: PCMetrics, accepted: Int, at time: TimeInterval) -> Bool {
        guard start == nil, time.isFinite else { return false }
        start = Snapshot(metrics, accepted: accepted, at: time)
        return true
    }

    mutating func sample(_ metrics: PCMetrics, accepted: Int, at time: TimeInterval) -> PCSessionRates? {
        guard let previous = start else { return nil }
        let elapsed = time - previous.time
        guard elapsed.isFinite, elapsed > 0 else { return nil }
        let result = PCSessionRates(interval: elapsed,
            receivedBytes: metrics.received - previous.received, sentBytes: metrics.sent - previous.sent,
            mediaBytes: metrics.mediaReceived - previous.media, decodedFrames: metrics.frames - previous.decoded,
            acceptedFrames: accepted - previous.accepted)
        start = result.isIdle ? nil : Snapshot(metrics, accepted: accepted, at: time)
        return result
    }
}
