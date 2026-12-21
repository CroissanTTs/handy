import Foundation

/// One completed interval on the desktop or controller channel. Byte counts include
/// Handy framing, excluding transport overhead and the separate file connection.
public struct PCSessionRates: Sendable {
    public let interval: TimeInterval
    public let receivedBytes, sentBytes, mediaBytes: Int
    public let decodedFrames, acceptedFrames: Int
    public internal(set) var cursorOnlyFrames = 0

    /// Decoded full pictures replaced by a newer picture before RGB conversion.
    public internal(set) var avoidedVideoConversions = 0

    /// Paired per-picture means over AVC pictures actually converted in this sample.
    /// These stages are part of processing, not extra network or presentation time.
    public struct Video: Sendable {
        public let samples: Int
        public let decodeMS, conversionMS: Double
    }

    public internal(set) var video: Video?

    public var receivedBytesPerSecond: Double { Double(receivedBytes) / interval }
    public var sentBytesPerSecond: Double { Double(sentBytes) / interval }
    public var mediaBytesPerSecond: Double { Double(mediaBytes) / interval }
    public var decodedFPS: Double { Double(decodedFrames) / interval }
    /// Complete frames accepted by the UI callback, independent of screen refresh.
    public var acceptedFPS: Double { Double(acceptedFrames) / interval }
    /// Callbacks carrying image data (including lossless corrections), excluding cursor-only updates.
    public var pictureFPS: Double { Double(acceptedFrames - cursorOnlyFrames) / interval }
    public var isIdle: Bool {
        receivedBytes == 0 && sentBytes == 0 && mediaBytes == 0 && decodedFrames == 0 && acceptedFrames == 0
    }
}

/// Each PCSession owns a fresh meter. Only keep the starting counters, never frame data.
struct PCSessionRateMeter {
    private struct Snapshot {
        let time: TimeInterval
        let received, sent, media, decoded, accepted, cursorOnly: Int

        init(_ metrics: PCMetrics, accepted: Int, cursorOnly: Int, at time: TimeInterval) {
            self.time = time
            received = metrics.received
            sent = metrics.sent
            media = metrics.mediaReceived
            decoded = metrics.frames
            self.accepted = accepted
            self.cursorOnly = cursorOnly
        }
    }

    private var start: Snapshot?
    private var pictures = 0
    private var avoided = 0
    private var decode: TimeInterval = 0
    private var conversion: TimeInterval = 0

    mutating func recordVideo(_ timing: PCVideoFrameTiming) {
        guard active else { return }
        pictures += 1
        decode += timing.decode
        conversion += timing.conversion
    }

    mutating func avoidedVideoConversion() {
        if active { avoided += 1 }
    }

    mutating func discardVideo() {
        avoided = 0
        pictures = 0
        decode = 0
        conversion = 0
    }

    var active: Bool { start != nil }

    mutating func begin(_ metrics: PCMetrics, accepted: Int, cursorOnly: Int = 0, at time: TimeInterval) -> Bool {
        guard start == nil, time.isFinite else { return false }
        start = Snapshot(metrics, accepted: accepted, cursorOnly: cursorOnly, at: time)
        return true
    }

    mutating func sample(_ metrics: PCMetrics, accepted: Int, cursorOnly: Int = 0, at time: TimeInterval) -> PCSessionRates? {
        guard let previous = start else { return nil }
        let elapsed = time - previous.time
        guard elapsed.isFinite, elapsed > 0 else { return nil }
        var result = PCSessionRates(interval: elapsed,
            receivedBytes: metrics.received - previous.received, sentBytes: metrics.sent - previous.sent,
            mediaBytes: metrics.mediaReceived - previous.media, decodedFrames: metrics.frames - previous.decoded,
            acceptedFrames: accepted - previous.accepted, cursorOnlyFrames: cursorOnly - previous.cursorOnly)
        result.avoidedVideoConversions = avoided
        if pictures > 0 {
            let scale = 1_000 / Double(pictures)
            result.video = .init(samples: pictures, decodeMS: decode * scale, conversionMS: conversion * scale)
        }
        discardVideo()
        start = result.isIdle ? nil : Snapshot(metrics, accepted: accepted, cursorOnly: cursorOnly, at: time)
        return result
    }
}
