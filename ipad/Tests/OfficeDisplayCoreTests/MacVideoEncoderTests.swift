#if os(macOS)
import XCTest
@testable import OfficeDisplayCore

final class MacVideoEncoderTests: XCTestCase {
    private func pixels(_ image: CGImage) throws -> Data {
        let space = try XCTUnwrap(CGColorSpace(name: CGColorSpace.sRGB))
        let canvas = try XCTUnwrap(CGContext(data: nil, width: image.width, height: image.height,
            bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        return Data(bytes: try XCTUnwrap(canvas.data), count: image.height * canvas.bytesPerRow)
    }

    func testOnlyVideoMayFollowUnacknowledgedSplitVideoAndOverflowRestartsIDR() async throws {
        let encoder = MacFrameEncoder(strategy: .video), decoder = PCDecoder()
        for step in 0...2 {
            let number = UInt32(step + 1)
            let sample = try await encoder.encode(MacTestPicture.motion(step), sequence: number,
                at: Double(step) * 0.05, deltaLimit: step == 2 ? 24_576 : nil,
                videoLimit: step == 2 ? 60_000 : nil)
            let packet = try XCTUnwrap(sample)
            let kind: OfficeWire.Kind = step == 0 ? .visual : .h264
            XCTAssertEqual(try OfficeWire.header(packet.wire.prefix(5)).kind, kind)
            let frame = try XCTUnwrap(decoder.decode(kind, packet.wire.dropFirst(5)))
            XCTAssertEqual(frame.sequence, number)
            if step == 2 { XCTAssertEqual(packet.wire[6], 2) }
        }
        // A static sample cannot silently consume the repair plan or write an F
        // while a decoder may still reject the H sequence.
        let still = try MacTestPicture.motion(2)
        let duplicate = try await encoder.encode(still, sequence: 4, at: 0.15,
                                                 deltaLimit: 24_576, videoLimit: 60_000)
        XCTAssertNil(duplicate, "An unchanged capture need not wait a full RTT")
        do {
            let cursor = HostPicture(image: still.image, cursor: .zero)
            _ = try await encoder.encode(cursor, sequence: 4, at: 0.18,
                                         deltaLimit: 24_576, videoLimit: 60_000)
            XCTFail("A cursor update must wait for the outstanding H group")
        } catch is MacFrameEncoder.NeedsDrain {}
        do {
            _ = try await encoder.encode(MacTestPicture.motion(3), sequence: 4, at: 0.20,
                                         deltaLimit: 32, videoLimit: 32)
            XCTFail("Packet exceeded remaining bytes")
        } catch is MacFrameEncoder.NeedsDrain {}
        // A discarded predictor cannot become the reference for the next picture.
        let fresh = try await encoder.encode(MacTestPicture.motion(4), sequence: 4, at: 0.40)
        let packet = try XCTUnwrap(fresh)
        XCTAssertTrue(packet.isVideo)
        XCTAssertTrue(try AVCAccessUnit(packet.wire.dropFirst(24)).isIDR)
        XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, 4)
    }

    func testMotionAndStaticLosslessRecovery() async throws {
        let encoder = MacFrameEncoder(strategy: .video), decoder = PCDecoder()
        var metrics = MacHostMetrics(start: 0)
        var videoBytes = 0
        for step in 0...5 {
            let picture = try MacTestPicture.motion(step)
            let result = try await encoder.encode(picture, sequence: UInt32(step + 1), at: Double(step) / 24)
            let packet = try XCTUnwrap(result)
            let header = try OfficeWire.header(packet.wire.prefix(5))
            XCTAssertEqual(header.kind, step == 0 ? .visual : .h264)
            XCTAssertEqual(header.payloadBytes, packet.wire.count - 5)
            XCTAssertFalse(packet.isDelta)
            if step > 0 {
                let unit = try AVCAccessUnit(packet.wire.dropFirst(24))
                XCTAssertEqual(unit.isIDR, step == 1)
                XCTAssertEqual(unit.isIDR, packet.wire[6] == 3)
                XCTAssertEqual(unit.sps != nil && unit.pps != nil, unit.isIDR)
                videoBytes += packet.wire.count
            }
            _ = metrics.record(packet, began: 0, captured: 0, now: Double(step) / 24)
            let frame = try XCTUnwrap(decoder.decode(header.kind, packet.wire.dropFirst(5)))
            XCTAssertEqual(frame.sequence, UInt32(step + 1))
            XCTAssertEqual([frame.image.width, frame.image.height, frame.x, frame.y], [321, 181, 320, 180])
            XCTAssertTrue(frame.visible)
            let reference = try pixels(picture.image), actual = try pixels(frame.image)
            for (x, y) in [(0, 0), (320, 180), (40 + 16 * step, 20), (16, 120)] {
                for channel in 0..<3 {
                    let i = (y * frame.image.width + x) * 4 + channel
                    XCTAssertLessThanOrEqual(abs(Int(reference[i]) - Int(actual[i])), 14)
                }
            }
        }
        XCTAssertEqual(metrics.videoFrames, 5)
        XCTAssertEqual(metrics.videoBytes, videoBytes)
        XCTAssertEqual(metrics.fullFrames, 6)
        print("Synthetic Mac H.264 hardware=\(String(describing: metrics.hardwareVideo)), bytes=\(videoBytes)")
        let still = try MacTestPicture.motion(5)
        let quiet = try await encoder.encode(still, sequence: 7, at: 1)
        XCTAssertNil(quiet)
        let repair = try await encoder.encode(still, sequence: 7, at: 1.5)
        let packet = try XCTUnwrap(repair)
        XCTAssertTrue(packet.isRepair)
        let restored = try XCTUnwrap(decoder.decode(.tiles, packet.wire.dropFirst(5)))
        XCTAssertEqual(try pixels(restored.image), try pixels(still.image))
        let idle = try await encoder.encode(still, sequence: 8, at: 3)
        XCTAssertNil(idle)
        let resumed = try await encoder.encode(MacTestPicture.motion(6), sequence: 8, at: 4)
        let video = try XCTUnwrap(resumed)
        XCTAssertEqual(video.wire[6], 3)
        XCTAssertNotNil(try decoder.decode(.h264, video.wire.dropFirst(5)))
    }

    func testAVCCBoundariesAndMultipleSlices() throws {
        let sps = Data([0x67, 66, 0, 31]), pps = Data([0x68, 1])
        func convert(_ bytes: [UInt8], _ size: Int = 1, limit: Int = 1000) throws -> MacVideoEncoder.Picture {
            try MacVideoEncoder.annexB(Data(bytes), length: size, sps: sps, pps: pps, limit: limit)
        }
        let idr = try convert([2, 9, 16, 2, 6, 1, 2, 0x65, 0x80, 2, 0x65, 0x40])
        XCTAssertTrue(idr.idr)
        XCTAssertEqual(try AVCAccessUnit(idr.body).types, [7, 8, 6, 5, 5])
        let p = try convert([0, 2, 0x41, 0x80], 2)
        XCTAssertFalse(p.idr)
        XCTAssertEqual(try AVCAccessUnit(p.body).types, [1])
        XCTAssertEqual(try convert([0, 0, 0, 2, 0x41, 0x80], 4, limit: 6).body, p.body)
        XCTAssertThrowsError(try convert([2, 0x65, 0x80], limit: 19))
        XCTAssertThrowsError(try convert([0, 0, 2, 0x41, 0x80], 3))
        XCTAssertThrowsError(try convert([0, 0, 2], 4))
        XCTAssertThrowsError(try convert([0xff, 0xff, 0xff, 0xff, 1, 2], 4))
        for bytes: [UInt8] in [[], [0], [1, 5], [2, 0x81, 1], [2, 0x62, 1], [2, 6, 1],
                               [2, 0x41, 0x80, 2, 0x65, 0x80]] {
            XCTAssertThrowsError(try convert(bytes))
        }
    }

    func testOfficeLowRatesResizeAndSpeculativeDrain() async throws {
        for encoder in [MacFrameEncoder(), MacFrameEncoder(rateKbps: 256, strategy: .video),
                        MacFrameEncoder(rateKbps: 512, strategy: .video)] {
            for i in 1...3 {
                let value = try await encoder.encode(MacTestPicture.motion(i), sequence: UInt32(i))
                XCTAssertEqual(value?.wire[4], OfficeWire.Kind.visual.rawValue)
                XCTAssertEqual(value?.videoFailed, false)
            }
        }
        let encoder = MacFrameEncoder(rateKbps: 1024, strategy: .video)
        _ = try await encoder.encode(MacTestPicture.motion(1), sequence: 1)
        do {
            _ = try await encoder.encode(MacTestPicture.motion(2), sequence: 2, deltaLimit: 24 * 1024)
            XCTFail("AVC must wait for an empty frame window")
        } catch is MacFrameEncoder.NeedsDrain {}
        for (i, w) in [321, 321, 320, 320].enumerated() {
            let picture = try MacTestPicture.motion(i + 2, width: w)
            let value = try await encoder.encode(picture, sequence: UInt32(i + 2))
            XCTAssertEqual(value?.isVideo, i != 2)
            XCTAssertEqual(value?.wire[6], i == 1 ? 2 : 3)
        }
    }

    func testAutoRequiresConsecutiveLargeChangesAndRestartsAfterCursorOrIdle() async throws {
        let encoder = MacFrameEncoder(strategy: .auto)
        let expected: [OfficeWire.Kind] = [.visual, .visual, .h264, .tiles, .visual, .h264, .visual, .h264]
        for (index, step) in [0, 1, 2, 2, 3, 4, 5, 6].enumerated() {
            let source = try MacTestPicture.motion(step)
            let picture = index == 3 ? HostPicture(image: source.image, cursor: nil) : source
            let time = Double(index) / 10 + (index >= 6 ? 2 : 0)
            let value = try await encoder.encode(picture, sequence: UInt32(index + 1), at: time)
            let packet = try XCTUnwrap(value)
            XCTAssertEqual(packet.wire[4], expected[index].rawValue)
            if index == 3 { XCTAssertTrue(packet.cursorOnly) }
            if packet.isVideo { XCTAssertEqual(packet.wire[6], 3) }
        }
    }

    // Timings cover normalized bitmap comparison, encoding and framing only, without
    // ScreenCaptureKit, transport, the presentation window or viewer decode.
    func testFullHDMotionAndByteBudget() async throws {
        let video = MacFrameEncoder(strategy: .video), office = MacFrameEncoder(), decoder = PCDecoder()
        var samples = [Double](), videoBytes = 0, officeBytes = 0, predicted = 0
        for i in 0...24 {
            let picture = try MacTestPicture.motion(i, width: 1920, height: 1080)
            let started = ProcessInfo.processInfo.systemUptime
            let encoded = try await video.encode(picture, sequence: UInt32(i + 1))
            let elapsed = (ProcessInfo.processInfo.systemUptime - started) * 1000
            let packet = try XCTUnwrap(encoded)
            let jpeg = try await office.encode(picture, sequence: UInt32(i + 1))
            let preview = try XCTUnwrap(jpeg)
            XCTAssertEqual(preview.wire[4], OfficeWire.Kind.visual.rawValue)
            if i == 0 {
                XCTAssertEqual(packet.wire[4], OfficeWire.Kind.visual.rawValue)
                continue
            }
            XCTAssertTrue(packet.isVideo)
            XCTAssertLessThanOrEqual(packet.wire.count, 4096 * 125 / 2)
            if packet.wire[6] == 2 { predicted += 1 }
            let frame = try XCTUnwrap(decoder.decode(.h264, packet.wire.dropFirst(5)))
            XCTAssertEqual([frame.image.width, frame.image.height, frame.x, frame.y], [1920, 1080, 1919, 1079])
            samples.append(elapsed)
            videoBytes += packet.wire.count
            officeBytes += preview.wire.count
        }
        XCTAssertGreaterThan(predicted, 0)
        XCTAssertLessThan(videoBytes, officeBytes)
        samples.sort()
        print("Synthetic 1080p 24 updates: H=\(videoBytes) V=\(officeBytes) P=\(predicted) encode_ms p50=\(samples[11]) p95=\(samples[22])")
    }

    @MainActor
    func testSyntheticMotionStopsAndDisconnectResets() async throws {
        let pattern = SyntheticDesktop(), encoder = MacFrameEncoder(strategy: .video)
        let first = try pattern.capture()
        _ = try await encoder.encode(first, sequence: 1)
        pattern.requestMotion()
        for i in 1...64 {
            let picture = try pattern.capture()
            XCTAssertEqual(picture.cursor, first.cursor)
            let packet = try await encoder.encode(picture, sequence: UInt32(i + 1))
            XCTAssertEqual(packet?.isVideo, true)
        }
        let settled = try await encoder.encode(pattern.capture(), sequence: 66, at: 20)
        XCTAssertNil(settled)
        let repair = try await encoder.encode(pattern.capture(), sequence: 66, at: 20.5)
        XCTAssertEqual(repair?.isRepair, true)
        pattern.requestMotion()
        _ = try pattern.capture()
        pattern.apply(nil)
        XCTAssertEqual(try pixels(pattern.capture().image), try pixels(first.image))
    }
}
#endif
