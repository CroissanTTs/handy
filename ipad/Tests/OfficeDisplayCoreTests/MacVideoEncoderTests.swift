#if os(macOS)
import VideoToolbox
import XCTest
@testable import OfficeDisplayCore

final class MacVideoEncoderTests: XCTestCase {
    func testFullSizeVideoPoolValidatesCodedExtentAndRowPitch() throws {
        for (w, h) in [(1280, 720), (1279, 720), (1280, 719), (321, 181), (1661, 1080)] {
            let encoder = try MacVideoEncoder(width: w, height: h, rateKbps: 4096, cadence: .smooth)
            let surface = encoder.makeFullSurface()
            if encoder.hardware != true {
                XCTAssertNil(surface)
            } else {
                let pixels = try XCTUnwrap(surface)
                XCTAssertEqual(CVPixelBufferGetWidth(pixels), w + w % 2)
                XCTAssertEqual(CVPixelBufferGetHeight(pixels), h + h % 2)
                XCTAssertGreaterThanOrEqual(CVPixelBufferGetBytesPerRow(pixels), (w + w % 2) * 4)
                XCTAssertEqual(CVPixelBufferGetPixelFormatType(pixels), kCVPixelFormatType_32BGRA)
                XCTAssertFalse(MacVideoEncoder.fitsFullFrame(pixels, width: w - 2, height: h))
                XCTAssertFalse(MacVideoEncoder.fitsFullFrame(pixels, width: w, height: h + 2))
                if w % 2 != 0 || h % 2 != 0 {
                    XCTAssertThrowsError(try encoder.encodeFull(pixels, captured: true))
                }
            }
        }
    }

    func testSubmittedFramesStayImmutableAcrossMotionAndDuplicates() async throws {
        var retained: CVPixelBuffer?
        var ready = 0
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth) {
            session, pixels, time, duration, properties, info, callback in
            ready += 1
            if ready == 2 { retained = pixels }
            if ready > 2 { XCTAssertFalse(retained === pixels) }
            return MacVideoEncoder.submit(session, pixels, time, duration, properties, info, callback)
        }
        func snapshot() throws -> Data {
            let buffer = try XCTUnwrap(retained)
            guard CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else {
                throw PCDecoder.Failure.image
            }
            defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
            return Data(bytes: try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer)),
                        count: CVPixelBufferGetBytesPerRow(buffer) * CVPixelBufferGetHeight(buffer))
        }
        var original: Data?
        let decoder = PCDecoder(dictionary: true)
        for step in 0..<9 {
            let frame = try MacTestPicture.motion(step, width: 1280, height: 720)
            let value = try await encoder.encode(frame, sequence: UInt32(step + 1), at: Double(step) / 60)
            let packet = try XCTUnwrap(value)
            let kind: OfficeWire.Kind = packet.isVideo ? .h264 : .visual
            XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, UInt32(step + 1))
            if ready == 2 {
                original = try snapshot()
                if packet.hardwareVideo == true, let retained,
                   CVPixelBufferGetBytesPerRow(retained) == 1280 * 4 {
                    XCTAssertTrue(packet.usedVideoSurface, "The committed picture should retain the submitted pool surface")
                }
            }
            if let original { XCTAssertEqual(try snapshot(), original) }
            if ready >= 2 {
                let duplicate = try MacTestPicture.motion(step, width: 1280, height: 720)
                let repeatFrame = try await encoder.encode(duplicate, sequence: UInt32(step + 2),
                                                           at: (Double(step) + 0.25) / 60,
                                                           deltaLimit: 24_576, videoLimit: 60_000)
                XCTAssertNil(repeatFrame)
                let reusable = await encoder.canReusePixels(of: duplicate)
                XCTAssertTrue(reusable, "Do not remap and scan the same duplicate while waiting for ACK")
                let again = try await encoder.encode(duplicate, sequence: UInt32(step + 2),
                                                     at: (Double(step) + 0.5) / 60,
                                                     deltaLimit: 24_576, videoLimit: 60_000)
                XCTAssertNil(again)
                if let original { XCTAssertEqual(try snapshot(), original) }
            }
        }
        XCTAssertGreaterThanOrEqual(ready, 7)
        XCTAssertNotNil(original)
    }

    // Exercise the real session and codec while controlling one completion.
    func testPoolReferenceRestoresExactPixelsWithoutKeepingAnImageContext() async throws {
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        let still = try MacTestPicture.motion(2, width: 1280, height: 720)
        for step in 0...2 {
            let source = try step == 2 ? still : MacTestPicture.motion(step, width: 1280, height: 720)
            let value = try await encoder.encode(source, sequence: UInt32(step + 1), at: Double(step) / 60)
            let packet = try XCTUnwrap(value)
            XCTAssertTrue(packet.isVideo)
            XCTAssertNotNil(try decoder.decode(.h264, packet.wire.dropFirst(5)))
        }
        let idle = try await encoder.encode(still, sequence: 4, at: 1)
        XCTAssertNil(idle)
        var sequence: UInt32 = 4
        var repaired: PCFrame?
        for pass in 0..<32 {
            guard let packet = try await encoder.encode(still, sequence: sequence, at: 1.5 + Double(pass) / 10)
                else { break }
            XCTAssertTrue(packet.isRepair)
            XCTAssertFalse(packet.usedVideoSurface)
            repaired = try decoder.decode(.tiles, packet.wire.dropFirst(5))
            sequence += 1
        }
        let restored = try XCTUnwrap(repaired)
        XCTAssertEqual(try pixels(restored.image), try pixels(still.image))
        let resumed = try await encoder.encode(MacTestPicture.motion(3, width: 1280, height: 720),
                                               sequence: sequence, at: 6)
        let fresh = try XCTUnwrap(resumed)
        XCTAssertEqual(fresh.wire[6], 3)
        XCTAssertEqual(try decoder.decode(.h264, fresh.wire.dropFirst(5))?.sequence, sequence)
    }

    @MainActor
    func testAcknowledgementDuringCompressionRetainsTheVideoChain() async throws {
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        var checks = 0
        for step in 0..<5 {
            let sequence = UInt32(step + 1)
            let frame = try MacTestPicture.motion(step, width: 1280, height: 720)
            let value = try await encoder.encode(frame, sequence: sequence, at: Double(step) / 60,
                                                  deltaLimit: step >= 3 ? 24_576 : nil,
                                                  videoLimit: step == 3 ? 24 : (step == 4 ? 60_000 : nil)) {
                checks += 1
                return 60_000
            }
            let packet = try XCTUnwrap(value)
            if step >= 3 { XCTAssertTrue(packet.isVideo) }
            let decoded = try decoder.decode(packet.isVideo ? .h264 : .visual, packet.wire.dropFirst(5))
            XCTAssertEqual(decoded?.sequence, sequence)
        }
        XCTAssertEqual(checks, 1, "Only reconsider a packet that exceeded its original room")
    }

    func testCreditMissReusesHealthyHardwareOnlyForAFreshIndependentPicture() async throws {
        enum Trial: CaseIterable { case normal, expired, restartFailed, auto, cancelled, changedRate }
        // Optional alternating comparison. Both paths must pass the same
        // decode and freshness checks. Timing is never a pass criterion.
        let measure = ProcessInfo.processInfo.environment["HANDY_CREDIT_TRIAL"] == "1"
        let pairs: [Trial] = [.normal, .expired, .expired, .normal]
        let trials = measure ? Array(repeating: pairs, count: 6).flatMap { $0 } : Trial.allCases
        for scenario in trials {
            var times = [Int64]()
            let auto = scenario == .auto
            var failNext = false
            let encoder = MacFrameEncoder(strategy: auto ? .auto : .video, dictionary: true, cadence: .smooth) {
                session, pixels, time, duration, props, info, done in
                times.append(time.value)
                if failNext {
                    failNext = false
                    if time.value > 0 { return kVTVideoEncoderMalfunctionErr }
                }
                return MacVideoEncoder.submit(session, pixels, time, duration, props, info, done)
            }
            func source(_ step: Int) throws -> HostPicture {
                try MacTestPicture.motion(step, width: 1280, height: 720)
            }
            for step in 0..<3 {
                let sample = try await encoder.encode(source(step), sequence: UInt32(step + 1),
                                                      at: Double(step) / 60, motionHint: auto)
                if step == 2, sample?.hardwareVideo != true { throw XCTSkip("Requires hardware H.264") }
            }
            let dropped = try source(3)
            let attempt = Task {
                try await encoder.encode(dropped, sequence: 4, at: 0.05, motionHint: auto,
                                         deltaLimit: 24_576, videoLimit: 24) {
                    if scenario == .cancelled { withUnsafeCurrentTask { $0?.cancel() } }
                    return 25
                }
            }
            do {
                _ = try await attempt.value
                XCTFail("No credit for this picture")
            } catch is MacFrameEncoder.NeedsDrain {}
            if scenario == .changedRate { await encoder.reconfigure(rate: .kbps2048, strategy: .video) }
            let before = times
            failNext = scenario == .restartFailed
            let now = scenario == .expired ? 4.0 : 0.12
            let fresh = try source(4)
            let start = ProcessInfo.processInfo.systemUptime
            let result = try await encoder.encode(fresh, sequence: 4, at: now, motionHint: auto)
            let elapsed = (ProcessInfo.processInfo.systemUptime - start) * 1000
            let packet = try XCTUnwrap(result)
            if measure {
                print("credit-recovery mode=\(scenario) ms=\(elapsed) bytes=\(packet.wire.count)")
            }
            let next = try XCTUnwrap(before.last) + 1
            let expected: [Int64]
            switch scenario {
            case .expired, .cancelled, .changedRate: expected = [0]
            case .restartFailed: expected = [next, 0]
            case .normal, .auto: expected = [next]
            }
            XCTAssertEqual(Array(times.dropFirst(before.count)), expected, String(describing: scenario))
            let unit = try AVCAccessUnit(packet.wire.dropFirst(24))
            XCTAssertTrue(unit.isIDR && unit.sps != nil && unit.pps != nil)
            let decoder = PCDecoder(dictionary: true)
            let image = try XCTUnwrap(decoder.decode(.h264, packet.wire.dropFirst(5)))
            XCTAssertEqual(image.sequence, 4)
            let bytes = try pixels(image.image)
            XCTAssertLessThan(bytes[88 * 4 + 1], 160, "Do not replay the rejected stripe")
            XCTAssertGreaterThan(bytes[104 * 4 + 1], 180, "Show the latest capture on restart")
            let resumed = try await encoder.encode(source(5), sequence: 5, at: now + 0.02, motionHint: auto)
            let following = try XCTUnwrap(resumed)
            XCTAssertEqual(try decoder.decode(.h264, following.wire.dropFirst(5))?.sequence, 5)
        }
    }

    func testRejectedVideoBudgetDoesNotReplaceSubmittedSurface() async throws {
        let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth)
        func frame(_ step: Int) throws -> HostPicture {
            try MacTestPicture.motion(step, width: 1280, height: 720)
        }
        for step in 0...2 {
            let value = try await encoder.encode(frame(step), sequence: UInt32(step + 1), at: Double(step) / 60)
            XCTAssertNotNil(value)
        }
        do {
            _ = try await encoder.encode(frame(3), sequence: 4, at: 0.05,
                                         deltaLimit: 24_576, videoLimit: 24, refreshedVideoLimit: { 25 })
            XCTFail("Never commit a P frame larger than the unacknowledged budget")
        } catch is MacFrameEncoder.NeedsDrain {}
        let duplicate = try await encoder.encode(frame(2), sequence: 4, at: 0.06)
        XCTAssertNil(duplicate, "An unsent image became the comparison reference")
        let retried = try await encoder.encode(frame(3), sequence: 4, at: 0.07)
        let packet = try XCTUnwrap(retried)
        XCTAssertTrue(packet.isVideo)
        XCTAssertFalse(packet.usedVideoSurface)
        XCTAssertEqual(packet.wire[6], 3)
        XCTAssertEqual(try PCDecoder(dictionary: true).decode(.h264, packet.wire.dropFirst(5))?.sequence, 4)
    }

    private func skipping(_ times: Set<Int64>) -> MacVideoEncoder.Submit {
        { session, buffer, time, duration, properties, info, callback in
            guard times.contains(time.value) else {
                return MacVideoEncoder.submit(session, buffer, time, duration, properties, info, callback)
            }
            callback(noErr, [.frameDropped], nil)
            return noErr
        }
    }

    private func expectDrop(_ encoder: MacFrameEncoder, _ picture: HostPicture, sequence: UInt32,
                            at time: TimeInterval, pending: Bool = false) async throws {
        do {
            _ = try await encoder.encode(picture, sequence: sequence, at: time, deltaLimit: pending ? 24_576 : nil,
                                         videoLimit: pending ? 60_000 : nil)
            XCTFail("An isolated non-error drop must preserve motion without sending a frame")
        } catch is MacVideoEncoder.Dropped {}
    }

    func testIsolatedVideoDropKeepsLastSentPixelsSequenceAndPredictor() async throws {
        for pending in [false, true] {
            let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth,
                                          submitVideo: skipping([1]))
            let decoder = PCDecoder(dictionary: true)
            for step in 0...2 {
                let packet = try await encoder.encode(MacTestPicture.motion(step), sequence: UInt32(step + 1),
                                                      at: Double(step) / 60)
                let frame = try XCTUnwrap(packet)
                let expected: OfficeWire.Kind = step == 2 ? .h264 : .visual
                XCTAssertEqual(frame.wire[4], expected.rawValue)
                _ = try XCTUnwrap(decoder.decode(expected, frame.wire.dropFirst(5)))
            }
            let update = try MacTestPicture.motion(3)
            try await expectDrop(encoder, update, sequence: 4, at: 3.0 / 60, pending: pending)
            // The capture can be identical to the skipped one on the next tick.
            let retried = try await encoder.encode(update, sequence: 4, at: 4.0 / 60,
                                                    deltaLimit: pending ? 24_576 : nil,
                                                    videoLimit: pending ? 60_000 : nil)
            let frame = try XCTUnwrap(retried)
            XCTAssertTrue(frame.isVideo)
            XCTAssertFalse(frame.videoFailed)
            XCTAssertEqual(frame.wire[6], 2, "Keep the last transmitted IDR")
            XCTAssertEqual(try decoder.decode(.h264, frame.wire.dropFirst(5))?.sequence, 4)
        }
    }

    func testLargeVideoRebuildsAfterDroppedOrRejectedSubmission() async throws {
        for drop in [true, false] {
            let encoder = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth) {
                session, pixels, time, duration, props, info, complete in
                if time.value == 2 {
                    if drop {
                        complete(noErr, .frameDropped, nil)
                        return noErr
                    }
                    return kVTVideoEncoderMalfunctionErr
                }
                return MacVideoEncoder.submit(session, pixels, time, duration, props, info, complete)
            }
            let decoder = PCDecoder(dictionary: true)
            func capture(_ i: Int) throws -> HostPicture {
                try MacTestPicture.motion(i, width: 1280, height: 720)
            }
            var sequence: UInt32 = 1
            var retried = false, fellBack = false
            for i in 0..<7 {
                let picture = try capture(i)
                let now = Double(i) / 60
                let update: MacFrameEncoder.Encoded?
                do {
                    update = try await encoder.encode(picture, sequence: sequence, at: now)
                } catch is MacVideoEncoder.Dropped {
                    XCTAssertTrue(drop)
                    retried = true
                    update = try await encoder.encode(picture, sequence: sequence, at: now + 0.01)
                    XCTAssertTrue(update?.isVideo == true)
                }
                let packet = try XCTUnwrap(update)
                if packet.videoFailed {
                    fellBack = true
                    XCTAssertFalse(drop)
                    XCTAssertNotNil(packet.jpegCharge)
                    let same = try await encoder.encode(capture(i), sequence: sequence + 1, at: now + 0.001)
                    XCTAssertNil(same, "A rejected write corrupted the rebuilt reference")
                }
                let kind: OfficeWire.Kind = packet.isVideo ? .h264 : .visual
                XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, sequence)
                sequence += 1
            }
            XCTAssertEqual(retried, drop)
            XCTAssertEqual(fellBack, !drop)
        }
    }

    func testInitialAndConsecutiveVideoDropsStillFallBack() async throws {
        for times: Set<Int64> in [[0], [1, 2]] {
            let encoder = MacFrameEncoder(strategy: .video, submitVideo: skipping(times))
            _ = try await encoder.encode(MacTestPicture.motion(0), sequence: 1, at: 0)
            let first = try await encoder.encode(MacTestPicture.motion(1), sequence: 2, at: 0.05)
            var fallback = first
            if !times.contains(0) {
                XCTAssertTrue(first?.isVideo == true)
                try await expectDrop(encoder, MacTestPicture.motion(2), sequence: 3, at: 0.1)
                fallback = try await encoder.encode(MacTestPicture.motion(3), sequence: 3, at: 0.15)
            }
            let frame = try XCTUnwrap(fallback)
            XCTAssertTrue(frame.videoFailed)
            XCTAssertNotNil(frame.jpegCharge)
            let next = try await encoder.encode(MacTestPicture.motion(4), sequence: times.contains(0) ? 3 : 4, at: 0.2)
            XCTAssertNotNil(next?.jpegCharge)
        }
    }

    func testAmbiguousOrFailedVideoCompletionStillDisablesVideo() async throws {
        enum Fault: CaseIterable { case missing, noSample, duplicate, error, submitError, sampleAndDrop }
        for fault in Fault.allCases {
            let encoder = MacFrameEncoder(strategy: .video) { session, buffer, time, duration, props, info, done in
                guard time.value == 1 else {
                    return MacVideoEncoder.submit(session, buffer, time, duration, props, info, done)
                }
                switch fault {
                case .missing: break
                case .noSample: done(noErr, [], nil)
                case .duplicate:
                    done(noErr, .frameDropped, nil)
                    done(noErr, .frameDropped, nil)
                case .error: done(kVTVideoEncoderMalfunctionErr, .frameDropped, nil)
                case .submitError:
                    done(noErr, .frameDropped, nil)
                    return kVTVideoEncoderMalfunctionErr
                case .sampleAndDrop:
                    return MacVideoEncoder.submit(session, buffer, time, duration, props, info) { status, flags, sample in
                        done(status, flags.union(.frameDropped), sample)
                    }
                }
                return noErr
            }
            _ = try await encoder.encode(MacTestPicture.motion(0), sequence: 1, at: 0)
            let first = try await encoder.encode(MacTestPicture.motion(1), sequence: 2, at: 0.05)
            XCTAssertTrue(first?.isVideo == true)
            let failed = try await encoder.encode(MacTestPicture.motion(2), sequence: 3, at: 0.1)
            XCTAssertTrue(failed?.videoFailed == true, "\(fault)")
            XCTAssertNotNil(failed?.jpegCharge, "\(fault)")
            let next = try await encoder.encode(MacTestPicture.motion(3), sequence: 4, at: 0.15)
            XCTAssertNotNil(next?.jpegCharge, "\(fault)")
        }
    }

    func testRepeatedDropWhileVideoPendingDrainsAndRestartsWithIDR() async throws {
        let encoder = MacFrameEncoder(strategy: .video, submitVideo: skipping([1, 2]))
        _ = try await encoder.encode(MacTestPicture.motion(0), sequence: 1, at: 0)
        let first = try await encoder.encode(MacTestPicture.motion(1), sequence: 2, at: 0.05)
        XCTAssertTrue(first?.isVideo == true)
        try await expectDrop(encoder, MacTestPicture.motion(2), sequence: 3, at: 0.1, pending: true)
        do {
            _ = try await encoder.encode(MacTestPicture.motion(3), sequence: 3, at: 0.15,
                                         deltaLimit: 24_576, videoLimit: 60_000)
            XCTFail("Repeated drops must wait for the pending ACK")
        } catch is MacFrameEncoder.NeedsDrain {}
        let retry = try await encoder.encode(MacTestPicture.motion(3), sequence: 3, at: 0.20)
        let fresh = try XCTUnwrap(retry)
        XCTAssertTrue(fresh.isVideo)
        XCTAssertEqual(fresh.wire[6], 3)
        XCTAssertEqual(try PCDecoder().decode(.h264, fresh.wire.dropFirst(5))?.sequence, 3)
    }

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

    func testAVCCBlockOffsetAndSplitLengthProduceTheSameIndependentPicture() throws {
        func piece(_ bytes: [UInt8]) throws -> CMBlockBuffer {
            var block: CMBlockBuffer?
            let padded = [UInt8(0xff)] + bytes + [0xff]
            let status = padded.withUnsafeBytes { span -> OSStatus in
                let status = CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil,
                    blockLength: span.count, blockAllocator: nil, customBlockSource: nil, offsetToData: 1,
                    dataLength: bytes.count, flags: kCMBlockBufferAssureMemoryNowFlag, blockBufferOut: &block)
                guard status == noErr, let block else { return status }
                return CMBlockBufferReplaceDataBytes(with: span.baseAddress! + 1, blockBuffer: block,
                    offsetIntoDestination: 0, dataLength: bytes.count)
            }
            XCTAssertEqual(status, noErr)
            return try XCTUnwrap(block)
        }
        let bytes: [UInt8] = [0, 0, 0, 2, 9, 16, 0, 0, 0, 2, 6, 1,
                              0, 0, 0, 2, 0x65, 0x80, 0, 0, 0, 2, 0x65, 0x40]
        let sps = Data([0x67, 66, 0, 31]), pps = Data([0x68, 1])
        func read(_ block: CMBlockBuffer, limit: Int = 32) throws -> MacVideoEncoder.Picture {
            try MacVideoEncoder.annexB(block, length: 4, sps: sps, pps: pps, limit: limit)
        }
        let slice = (Data([99, 99]) + Data(bytes)).dropFirst(2)
        let expected = try MacVideoEncoder.annexB(slice, length: 4, sps: sps, pps: pps, limit: 32)
        XCTAssertEqual(try AVCAccessUnit(expected.body).types, [7, 8, 6, 5, 5])
        for split in [2, 5, 10, 17, bytes.count] {
            let block = try piece(Array(bytes.prefix(split)))
            if split < bytes.count {
                let tail = try piece(Array(bytes.dropFirst(split)))
                XCTAssertEqual(CMBlockBufferAppendBufferReference(block, targetBBuf: tail,
                    offsetToData: 0, dataLength: bytes.count - split, flags: 0), noErr)
                XCTAssertFalse(CMBlockBufferIsRangeContiguous(block, atOffset: 0, length: bytes.count))
            }
            XCTAssertThrowsError(try read(block, limit: 31))
            let frame = try read(block)
            XCTAssertTrue(frame.idr)
            XCTAssertEqual(frame.body, expected.body)
            XCTAssertEqual(CMBlockBufferFillDataBytes(with: 0, blockBuffer: block,
                offsetIntoDestination: 0, dataLength: bytes.count), noErr)
            XCTAssertEqual(frame.body, expected.body)
            XCTAssertThrowsError(try read(block))
        }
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

    func testSmoothHDStartupKeepsOneVideoPredictorAndCanRepairText() async throws {
        let width = 1280, height = 720
        let photo = try MacTestPicture.draw(width, height) { context in
            // A fine grayscale texture. Full random RGB noise can
            // legitimately exceed the encoder's maximum IDR size.
            let pixels = context.data!.assumingMemoryBound(to: UInt32.self)
            var seed: UInt32 = 0x7766
            for i in 0..<(width * height) {
                seed = seed &* 1664525 &+ 1013904223
                let tone = (seed >> 28) &+ 64
                pixels[i] = 0xff00_0000 | (tone &* 0x010101)
            }
        }
        let flat = try MacTestPicture.draw(width, height)
        for strategy in [PCStrategy.video, .auto] {
            let encoder = MacFrameEncoder(strategy: strategy, dictionary: true, cadence: .smooth)
            let decoder = PCDecoder(dictionary: true)
            let first = try await encoder.encode(strategy == .video ? flat : photo, sequence: 1, at: 0)
            let packet = try XCTUnwrap(first)
            guard packet.isVideo else { return XCTFail("Expected an initial IDR for \(strategy), got \(packet.wire.count) B") }
            XCTAssertEqual(packet.wire[6], 3)
            let image = try XCTUnwrap(decoder.decode(.h264, packet.wire.dropFirst(5)))
            XCTAssertEqual(image.image.width, width)
            XCTAssertEqual(image.image.height, height)
            // Cold encoder creation and the first ACK can take over 250 ms.
            let second = try await encoder.encode(MacTestPicture.motion(1, width: width, height: height),
                                                   sequence: 2, at: 0.32)
            let next = try XCTUnwrap(second)
            XCTAssertTrue(next.isVideo, "Do not insert another large JPEG after the IDR")
            XCTAssertEqual(try decoder.decode(.h264, next.wire.dropFirst(5))?.sequence, 2)
        }
        // Keep a decodable preview even if the first IDR exceeds the
        // per-frame ceiling on a particular VideoToolbox implementation.
        let noise = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        let heavy = try await noise.encode(MacTestPicture.texture(width, height), sequence: 1, at: 0)
        let fallback = try XCTUnwrap(heavy)
        XCTAssertFalse(fallback.videoFailed)
        let decoder = PCDecoder(dictionary: true)
        XCTAssertNotNil(try decoder.decode(fallback.isVideo ? .h264 : .visual, fallback.wire.dropFirst(5)))
        let display = MacFrameEncoder(strategy: .video, dictionary: true, cadence: .smooth)
        _ = try await display.encode(flat, sequence: 1, at: 1)
        let edit = try MacTestPicture.draw(width, height, cursor: flat.cursor) { context in
            context.draw(flat.image, in: CGRect(x: 0, y: 0, width: width, height: height))
            context.setFillColor(gray: 1, alpha: 1)
            context.fill(CGRect(x: 12, y: 4, width: 8, height: 16))
        }
        let correction = try await display.encode(edit, sequence: 2, at: 1.4)
        XCTAssertEqual(correction?.isDelta, true)
        for (strategy, dict, regions, sequence) in [(PCStrategy.auto, true, false, UInt32(1)),
                                                     (.video, false, false, 1), (.video, true, true, 1),
                                                     (.office, true, false, 1), (.video, true, false, 12)] {
            let encoder = MacFrameEncoder(strategy: strategy, dictionary: dict, regions: regions, cadence: .smooth)
            let still = try await encoder.encode(flat, sequence: sequence, at: 1)
            XCTAssertNotNil(still?.jpegCharge)
        }
    }

    func testSmoothFirstPhotoDoesNotSpendNearlyASecondOrChangeOfficePreviews() async throws {
        let width = 896, height = 640
        let page = try MacTestPicture.texture(width, height)
        func preview(_ cadence: MacStreamCadence, _ strategy: PCStrategy,
                     _ dictionary: Bool = true) async throws -> MacFrameEncoder.Encoded {
            let encoder = MacFrameEncoder(strategy: strategy, dictionary: dictionary, cadence: cadence)
            let packet = try await encoder.encode(page, sequence: 1, at: 0)
            return try XCTUnwrap(packet)
        }
        let base = try await preview(.standard, .auto)
        XCTAssertGreaterThan(try XCTUnwrap(base.jpegCharge), 0.5)
        let office = try await preview(.smooth, .office)
        let legacy = try await preview(.smooth, .auto, false)
        XCTAssertEqual(office.wire, base.wire)
        XCTAssertEqual(legacy.wire, base.wire)
        let live = try await preview(.smooth, .auto)
        XCTAssertLessThan(live.wire.count, base.wire.count * 9 / 10)
        XCTAssertFalse(live.softened, "Do not downscale a full-resolution photo to meet the startup target")
        let decoder = PCDecoder(dictionary: true)
        let frame = try XCTUnwrap(decoder.decode(.visual, live.wire.dropFirst(5)))
        XCTAssertEqual(frame.image.width, width)
        XCTAssertEqual(frame.image.height, height)
    }

    func testSmoothVideoUsesOneCostlyPreviewAndRestartsWithAnIDROnChange() async throws {
        let width = 896, height = 640
        let page = try MacTestPicture.texture(width, height)
        for (cadence, dictionary, idle) in [(MacStreamCadence.smooth, true, false),
                                            (.standard, true, false), (.smooth, false, false), (.smooth, true, true)] {
            let encoder = MacFrameEncoder(strategy: .auto, dictionary: dictionary, cadence: cadence)
            let decoder = PCDecoder(dictionary: dictionary)
            let first = try await encoder.encode(page, sequence: 1, at: 0)
            let preview = try XCTUnwrap(first)
            let charge = try XCTUnwrap(preview.jpegCharge)
            if cadence == .smooth && dictionary {
                XCTAssertGreaterThanOrEqual(charge, 0.20, "Exercise the costly initial preview path")
                XCTAssertLessThan(charge, 0.50, "The compact photo still uses the full coordinate space")
            } else {
                XCTAssertGreaterThan(charge, 0.50, "The ordinary preview must remain unchanged")
            }
            XCTAssertNotNil(try decoder.decode(.visual, preview.wire.dropFirst(5)))
            let next = try MacTestPicture.motion(1, width: width, height: height)
            let sent = try await encoder.encode(next, sequence: 2, at: charge + (idle ? 0.8 : 0.02))
            let packet = try XCTUnwrap(sent)
            let live = cadence == .smooth && dictionary && !idle
            XCTAssertEqual(packet.isVideo, live)
            if live {
                guard packet.isVideo else { continue }
                XCTAssertTrue(try AVCAccessUnit(packet.wire.dropFirst(24)).isIDR)
                XCTAssertNotNil(try decoder.decode(.h264, packet.wire.dropFirst(5)))
                await encoder.reconfigure(rate: .kbps4096, strategy: .video)
                let changed = try MacTestPicture.motion(2, width: width, height: height)
                let after = try await encoder.encode(changed, sequence: 3, at: charge + 0.04)
                let restart = try XCTUnwrap(after)
                XCTAssertTrue(try AVCAccessUnit(restart.wire.dropFirst(24)).isIDR)
                XCTAssertNotNil(try decoder.decode(.h264, restart.wire.dropFirst(5)))
            } else {
                XCTAssertNotNil(try decoder.decode(.visual, packet.wire.dropFirst(5)))
            }
        }
    }

    func testSmoothMovingWindowCanCrossTileBoundariesWithoutLosingThePredictor() async throws {
        let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        for i in 0...5 {
            let source: HostPicture
            if i < 2 {
                source = try MacTestPicture.motion(i, width: 768, height: 512)
            } else {
                source = try MacTestPicture.draw(768, 512) { canvas in
                    canvas.setFillColor(gray: 1, alpha: 1)
                    canvas.fill(CGRect(x: min(i, 4) * 3, y: 20, width: 577, height: 270))
                    if i == 5 { canvas.fill(CGRect(x: 640, y: 401, width: 4, height: 4)) }
                }
            }
            let id = UInt32(i + 1)
            let sent = try await encoder.encode(source, sequence: id, at: 0.02 * Double(i))
            let packet = try XCTUnwrap(sent)
            let kind = try OfficeWire.header(packet.wire.prefix(5)).kind
            XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, id)
            if (2...4).contains(i) { XCTAssertTrue(packet.isVideo, "Moving edge on frame \(id)") }
            if i == 5 { XCTAssertEqual(kind, .tiles, "A small edit still uses lossless tiles immediately") }
        }
    }

    func testSmoothWindowAvoidsRepeatedOversizedTilesWithoutPreventingLosslessEdits() async throws {
        let width = 768, height = 512
        let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        for i in 0...13 {
            let source: HostPicture
            if i == 0 {
                source = try MacTestPicture.texture(width, height)
            } else if i == 1 {
                source = try MacTestPicture.motion(i, width: width, height: height)
            } else {
                source = try MacTestPicture.draw(width, height) { canvas in
                    // Six active tiles. A moving textured edge alone costs over
                    // one frame of the 4096 kbps budget, even after compression.
                    let phase = min(i, 12)
                    let pixels = canvas.data!.assumingMemoryBound(to: UInt32.self)
                    var seed = UInt32(phase * 337)
                    for y in 0..<64 {
                        for x in 0..<128 {
                            seed ^= seed << 13
                            seed ^= seed >> 17
                            seed ^= seed << 5
                            pixels[y * width + x] = seed | 0xff00_0000
                        }
                    }
                    canvas.setFillColor(gray: 1, alpha: 1)
                    canvas.fill(CGRect(x: 128, y: phase, width: 256, height: 3))
                    if i == 13 { canvas.fill(CGRect(x: 201, y: 202, width: 3, height: 12)) }
                }
            }
            let id = UInt32(i + 1)
            let frame = try await encoder.encode(source, sequence: id, at: Double(i) * 0.02)
            let packet = try XCTUnwrap(frame)
            let kind = try OfficeWire.header(packet.wire.prefix(5)).kind
            XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, id)
            if (2...12).contains(i) { XCTAssertTrue(packet.isVideo, "Frame \(id) used \(packet.wire.count) bytes") }
            if i == 13 { XCTAssertEqual(kind, .tiles) }
        }
    }

    func testAutoDoesNotTearDownVideoDuringTheVerticalPartOfAWindowDrag() async throws {
        // A window turning around can resemble a short COPY within the
        // desktop. Sustained scrolling in just one window still needs COPY.
        let w = 1024, h = 768
        for pipelined in [false, true] {
            let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
            var returned = false
            for i in 0..<20 {
                let frame = try i < 2 ? MacTestPicture.motion(i, width: w, height: h)
                    : MacTestPicture.draw(w, h) { canvas in
                        for y in 0..<416 {
                            canvas.setFillColor(red: CGFloat(y % 113) / 113, green: CGFloat(y % 127) / 127,
                                                blue: 1, alpha: 1)
                            canvas.fill(CGRect(x: 110, y: 96 + 3 * i + y, width: 640, height: 1))
                        }
                    }
                let t = 0.02 * Double(i), n = UInt32(i + 1)
                let pending = pipelined && i >= 3
                let sent: MacFrameEncoder.Encoded?
                do {
                    sent = try await enc.encode(frame, sequence: n, at: t,
                        deltaLimit: pending ? 32_000 : nil, videoLimit: pending ? 65_536 : nil)
                } catch is MacFrameEncoder.NeedsDrain {
                    XCTAssertGreaterThanOrEqual(i, 12)
                    sent = try await enc.encode(frame, sequence: n, at: t + 0.001)
                }
                let packet = try XCTUnwrap(sent)
                if i >= 2, i < 12 { XCTAssertTrue(packet.isVideo, "Discarded predictor on frame \(n)") }
                if packet.isScroll { returned = true; break }
            }
            XCTAssertTrue(returned)
        }
    }

    func testSeparatedVerticalSamplesOfASidewaysDragDoNotProveScrolling() async throws {
        // A window moves sideways between the two probes. Both probes see
        // pure vertical shifts, but their edges no longer line up.
        let w = 1024, h = 768
        for pendingAtTurn in [true, false] {
            let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
            let decoder = PCDecoder(dictionary: true)
            for i in 0...15 {
                let x = 96 + min(max(i - 3, 0), 9) * 5
                let frame = try i < 2 ? MacTestPicture.motion(i, width: w, height: h)
                    : MacTestPicture.draw(w, h) { canvas in
                        for y in 0..<416 {
                            canvas.setFillColor(red: CGFloat(y % 113) / 113, green: CGFloat(y % 127) / 127,
                                                blue: 1, alpha: 1)
                            canvas.fill(CGRect(x: x, y: 96 + 3 * i + y, width: 640, height: 1))
                        }
                    }
                let n = UInt32(i + 1)
                let pending = i >= 3 && (i < 13 || pendingAtTurn)
                let sent = try await enc.encode(frame, sequence: n, at: Double(i) * 0.0201,
                    deltaLimit: pending ? 32_000 : nil, videoLimit: pending ? 65_536 : nil)
                let packet = try XCTUnwrap(sent)
                let kind = try OfficeWire.header(packet.wire.prefix(5)).kind
                XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, n)
                if i >= 2 { XCTAssertTrue(packet.isVideo, "Lost predictor on frame \(n)") }
            }
        }
    }

    func testFullVideoWindowDrainsForSustainedScrollingWithoutLosingTheReference() async throws {
        // Each new capture starts while the preceding H is awaiting its
        // ACK. Constant motion must not lock auto into lossy video forever.
        let w = 1024, h = 768
        let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        let decoder = PCDecoder(dictionary: true)
        var sawScroll = false
        for i in 0..<20 {
            let frame = try i < 2 ? MacTestPicture.motion(i + 1, width: w, height: h)
                : MacTestPicture.scrolling(9 * (i - 2), width: w, height: h)
            let n = UInt32(i + 1), t = Double(i) * 0.02
            let encoded: MacFrameEncoder.Encoded?
            if i <= 2 {
                encoded = try await encoder.encode(frame, sequence: n, at: t)
            } else {
                do {
                    encoded = try await encoder.encode(frame, sequence: n, at: t,
                        deltaLimit: 32_000, videoLimit: 65_536)
                } catch is MacFrameEncoder.NeedsDrain {
                    XCTAssertGreaterThanOrEqual(i, 8, "A brief vertical drag must not discard the predictor")
                    // Resume with the same sequence after the prior H was acknowledged.
                    encoded = try await encoder.encode(frame, sequence: n, at: t + 0.001)
                }
            }
            let packet = try XCTUnwrap(encoded)
            let kind = try OfficeWire.header(packet.wire.prefix(5)).kind
            XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, n)
            if packet.isScroll { sawScroll = true; break }
            if i >= 2 { XCTAssertTrue(packet.isVideo) }
        }
        XCTAssertTrue(sawScroll, "A full window of acknowledged H packets never returned to COPY")
    }

    func testSmoothDragKeepsPredictorAcrossBriefScrollAndReturnsToLosslessOnSustainedScroll() async throws {
        for (width, height, cadence) in [(1024, 768, MacStreamCadence.smooth),
                                         (1024, 768, .standard), (1661, 1080, .smooth)] {
            let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: cadence)
            let decoder = PCDecoder(dictionary: true)
            func send(_ source: HostPicture, _ id: UInt32, _ at: Double) async throws -> MacFrameEncoder.Encoded {
                let sent = try await encoder.encode(source, sequence: id, at: at)
                let packet = try XCTUnwrap(sent)
                let kind = try OfficeWire.header(packet.wire.prefix(5)).kind
                XCTAssertEqual(try decoder.decode(kind, packet.wire.dropFirst(5))?.sequence, id)
                return packet
            }
            _ = try await send(MacTestPicture.motion(1, width: width, height: height), 1, 0)
            _ = try await send(MacTestPicture.motion(2, width: width, height: height), 2, 0.02)
            let video = try await send(MacTestPicture.scrolling(0, width: width, height: height), 3, 0.04)
            XCTAssertTrue(video.isVideo)
            for (i, offset) in [9, 18, 27, 36, 45, 54, 63].enumerated() {
                let image = try MacTestPicture.scrolling(offset, width: width, height: height)
                let packet = try await send(image, UInt32(i+4), 0.06 + 0.02 * Double(i))
                if i < 3 && cadence == .smooth {
                    XCTAssertTrue(packet.isVideo, "Brief vertical motion during a drag should not restart AVC")
                    if width == 1661, video.hardwareVideo == true {
                        XCTAssertTrue(packet.usedVideoSurface, "The full-size session started before this scroll")
                    }
                } else if i == 6 || cadence == .standard {
                    XCTAssertTrue(packet.isScroll, "Return to COPY on sustained scrolling")
                }
            }
            let next = try await send(MacTestPicture.motion(4, width: width, height: height), 11, 0.21)
            XCTAssertEqual(next.isVideo, cadence == .smooth)
            if next.isVideo { XCTAssertEqual(next.wire[6], 3, "A tile discarded the old predictor") }
        }
    }

    func testIdlePreparationDoesNotHoldTheSamplerWhileThePrivateFrameIsPending() async throws {
        let still = try MacTestPicture.motion(0)
        let started = expectation(description: "Only the primer should have been submitted")
        let finish = DispatchSemaphore(value: 0)
        defer { finish.signal() }
        let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth) {
            session, pixels, time, duration, props, info, done in
            if time.value == 0 {
                started.fulfill()
                XCTAssertEqual(finish.wait(timeout: .now() + 2), .success,
                               "Waiting for the private frame must not block capture or the first duplicate")
            }
            return MacVideoEncoder.submit(session, pixels, time, duration, props, info, done)
        }
        let probe = try MacVideoEncoder(width: 321, height: 181, rateKbps: 4096, cadence: .smooth)
        if probe.hardware != true { throw XCTSkip("Requires hardware H.264") }
        _ = try await enc.encode(still, sequence: 1, at: 0)
        let scheduled = await enc.prepareFirstMotion(at: 0.25)
        XCTAssertTrue(scheduled)
        await fulfillment(of: [started], timeout: 2)
        let duplicate = try await enc.encode(still, sequence: 2, at: 0.26)
        XCTAssertNil(duplicate)
        let point = HostCursor(width: 321, height: 181, position: CGPoint(x: 50, y: 60))
        let cursor = try await enc.encodeCursor(point, sequence: 2)
        XCTAssertEqual(cursor?.early, .cursor)
        finish.signal()
        let current = try await enc.encode(MacTestPicture.motion(1), sequence: 3, at: 0.28, motionHint: true)
        XCTAssertEqual(current?.isVideo, true)
        XCTAssertEqual(current?.wire[6], 3)
    }

    func testIdlePreparationIsLocalAndFirstMotionIsIndependentlyDecodable() async throws {
        let still = try MacTestPicture.motion(0, width: 1280, height: 720)
        let moved = try MacTestPicture.motion(1, width: 1280, height: 720)
        var times = [Int64]()
        let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth) {
            session, pixels, time, duration, props, info, done in
            times.append(time.value)
            return MacVideoEncoder.submit(session, pixels, time, duration, props, info, done)
        }
        let first = try await enc.encode(still, sequence: 1, at: 0)
        XCTAssertEqual(first?.isVideo, false)
        let prepared = await enc.prepareFirstMotion(at: 0.1)
        XCTAssertTrue(prepared)
        let duplicate = await enc.prepareFirstMotion(at: 0.12)
        XCTAssertFalse(duplicate)
        let unchanged = try await enc.encode(still, sequence: 2, at: 0.13)
        XCTAssertNil(unchanged)
        let actual = try await enc.encode(moved, sequence: 2, at: 0.18, motionHint: true)
        let wire = try XCTUnwrap(actual?.wire)
        if actual?.hardwareVideo != true { throw XCTSkip("Requires hardware H.264") }
        XCTAssertEqual(times, [0, 1])
        XCTAssertEqual(wire[4], OfficeWire.Kind.h264.rawValue)
        let unit = try AVCAccessUnit(wire.dropFirst(24))
        XCTAssertTrue(unit.isIDR && unit.sps != nil && unit.pps != nil)
        let frame = try XCTUnwrap(PCDecoder(dictionary: true).decode(.h264, wire.dropFirst(5)))
        XCTAssertEqual(frame.sequence, 2)
        XCTAssertEqual(frame.image.width, 1280)
        XCTAssertEqual(frame.image.height, 720)
        let bytes = try pixels(frame.image)
        // The white stripe moved from x=32 to x=48. Ignore the unused alpha byte.
        XCTAssertLessThan(bytes[40 * 4 + 1], 160, "Neither the primer nor the old stripe may be visible")
        XCTAssertGreaterThan(bytes[56 * 4 + 1], 180, "The first desktop must already show the new stripe")
    }

    func testIdlePreparationSkipsOtherProfilesAndDoesNotPoisonVideoAfterFailure() async throws {
        let still = try MacTestPicture.motion(0)
        for enc in [MacFrameEncoder(strategy: .office, dictionary: true, cadence: .smooth),
                    MacFrameEncoder(strategy: .auto, dictionary: true),
                    MacFrameEncoder(strategy: .auto, cadence: .smooth),
                    MacFrameEncoder(strategy: .auto, dictionary: true, regions: true, cadence: .smooth),
                    MacFrameEncoder(rateKbps: 2048, strategy: .auto, dictionary: true, cadence: .smooth)] {
            _ = try await enc.encode(still, sequence: 1, at: 0)
            let prepared = await enc.prepareFirstMotion(at: 0.1)
            XCTAssertFalse(prepared)
        }
        var fail = true
        let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth) {
            session, pixels, time, duration, props, info, done in
            if fail { fail = false; return -1 }
            return MacVideoEncoder.submit(session, pixels, time, duration, props, info, done)
        }
        let empty = await enc.prepareFirstMotion(at: 0)
        XCTAssertFalse(empty)
        _ = try await enc.encode(still, sequence: 1, at: 0)
        let scheduled = await enc.prepareFirstMotion(at: 0.1)
        XCTAssertTrue(scheduled)
        let first = try await enc.encode(MacTestPicture.motion(1), sequence: 2, at: 0.2, motionHint: true)
        if fail {
            let probe = try MacVideoEncoder(width: 321, height: 181, rateKbps: 4096, cadence: .smooth)
            if probe.hardware != true { throw XCTSkip("Requires hardware H.264") }
            XCTFail("The first hardware submission must have been attempted")
        }
        XCTAssertEqual(first?.isVideo, true)
        XCTAssertEqual(first?.videoFailed, false)
    }

    func testIdleHardwareExpiresWithoutAnotherCapture() async throws {
        let page = try MacTestPicture.motionSequence(space: true)
        let base = try page(0)
        weak var allocated: VTCompressionSession?
        let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth) {
            session, buffer, time, duration, props, info, done in
            allocated = session
            return MacVideoEncoder.submit(session, buffer, time, duration, props, info, done)
        }
        let first = try await enc.encode(base, sequence: 1, at: 0)
        guard first?.hardwareVideo == true else { throw XCTSkip("Requires hardware H.264") }
        _ = try await enc.encode(base, sequence: 2, at: 0.9)
        let repair = try await enc.encode(base, sequence: 2, at: 1.55)
        XCTAssertEqual(repair?.isRepair, true)
        XCTAssertNotNil(allocated)
        try await Task.sleep(for: .milliseconds(3300))
        withExtendedLifetime(enc) {
            XCTAssertNil(allocated, "A static screen cannot keep a spare compression session alive")
        }
    }

    func testIdleHardwareCanResumeOnlyWithAnIndependentPicture() async throws {
        let page = try MacTestPicture.motionSequence(space: true)
        let base = try page(0), moved = try page(1)
        enum Case: CaseIterable { case quick, expired, reconfigured, dropped, missingKey }
        for scenario in Case.allCases {
            var submissions = [Int64]()
            let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth) {
                session, buffer, time, duration, props, info, done in
                submissions.append(time.value)
                if time.value > 0 && submissions.count == 2 {
                    XCTAssertNotNil(props, "Reusing hardware must explicitly request an IDR")
                    if scenario == .dropped {
                        done(noErr, [.frameDropped], nil)
                        return noErr
                    }
                    if scenario == .missingKey {
                        return MacVideoEncoder.submit(session, buffer, time, duration, nil, info, done)
                    }
                }
                return MacVideoEncoder.submit(session, buffer, time, duration, props, info, done)
            }
            let first = try await enc.encode(base, sequence: 1, at: 0)
            let original = try XCTUnwrap(first)
            XCTAssertTrue(original.isVideo)
            let decoder = PCDecoder(dictionary: true)
            _ = try decoder.decode(.h264, original.wire.dropFirst(5))
            _ = try await enc.encode(base, sequence: 2, at: 0.9)
            let still = try await enc.encode(base, sequence: 2, at: 1.55)
            let repair = try XCTUnwrap(still)
            XCTAssertTrue(repair.isRepair)
            _ = try decoder.decode(.tiles, repair.wire.dropFirst(5))
            if scenario == .reconfigured {
                await enc.reconfigure(rate: .kbps2048, strategy: .auto)
                await enc.reconfigure(rate: .kbps4096, strategy: .auto)
            }
            let next = try await enc.encode(moved, sequence: 3, at: scenario == .expired ? 5 : 2, motionHint: true)
            let resumed = try XCTUnwrap(next)
            let retained = original.hardwareVideo == true && scenario != .expired && scenario != .reconfigured
            XCTAssertEqual(Array(submissions.prefix(2)), [0, retained ? 1 : 0], "\(scenario)")
            XCTAssertTrue(resumed.isVideo)
            if resumed.isVideo {
                let unit = try AVCAccessUnit(resumed.wire.dropFirst(24))
                XCTAssertTrue(unit.isIDR && unit.sps != nil && unit.pps != nil)
                XCTAssertEqual(try decoder.decode(.h264, resumed.wire.dropFirst(5))?.sequence, 3)
            }
            if retained && scenario == .dropped {
                XCTAssertEqual(submissions, [0, 1, 0], "A failed restart must create a fresh hardware session")
            }
        }
    }

    // Fixed synthetic desktop pair. Compare the two media paths on identical
    // surfaces. The pacing value is a byte charge, not input-to-display latency.
    func testHorizontalDesktopSwitchStartsWithOneDecodableGroup() async throws {
        let width = 1920, height = 1080
        let left = try MacTestPicture.scrolling(0, width: width, height: height)
        let right = try MacTestPicture.scrolling(37, width: width, height: height)
        func slide(_ step: Int) throws -> HostPicture {
            try MacTestPicture.draw(width, height) { canvas in
                let x = 104 * step
                canvas.draw(left.image, in: CGRect(x: -x, y: 0, width: width, height: height))
                canvas.draw(right.image, in: CGRect(x: width - x + 12, y: 0, width: width, height: height))
            }
        }
        for hint in [false, true] {
            let enc = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
            let decoder = PCDecoder(dictionary: true)
            let base = try slide(0)
            let initial = try await enc.encode(base, sequence: 1, at: 0)
            let first = try XCTUnwrap(initial)
            let kind = try OfficeWire.header(first.wire.prefix(5)).kind
            _ = try decoder.decode(kind, first.wire.dropFirst(5))
            var window = MacFrameWindow(pipelineVideo: true, pcTiles: true, cadence: .smooth)
            try window.sent(start: 0, now: 0, bytes: first.wire.count, delta: first.isDelta, video: first.isVideo)
            _ = window.written(1)
            _ = try window.acknowledge(1, at: 0.01)
            // Include a real quiet repair so neither run can inherit a
            // previous video predictor from the initial connection.
            _ = try await enc.encode(base, sequence: 2, at: 0.9)
            let idle = try await enc.encode(base, sequence: 2, at: 1.55)
            let repair = try XCTUnwrap(idle)
            XCTAssertTrue(repair.isRepair)
            _ = try decoder.decode(.tiles, repair.wire.dropFirst(5))
            try window.sent(start: 1.55, now: 1.55, bytes: repair.wire.count, delta: true)
            _ = window.written(2)
            _ = try window.acknowledge(2, at: 1.56)
            var started: Double = 2, bytes = [Int](), idrs = 0
            for i in 1...6 {
                let value = try await enc.encode(slide(i), sequence: UInt32(i + 2), at: started, motionHint: hint && i == 1)
                let packet = try XCTUnwrap(value)
                let expected: OfficeWire.Kind = i == 1 && !hint ? .visual : .h264
                XCTAssertEqual(packet.wire[4], expected.rawValue)
                if packet.isVideo && packet.wire[6] == 3 { idrs += 1 }
                let decoded = try decoder.decode(expected, packet.wire.dropFirst(5))
                XCTAssertEqual(decoded?.sequence, UInt32(i + 2))
                bytes.append(packet.wire.count)
                try window.sent(start: started, now: started, bytes: packet.wire.count,
                                delta: packet.isDelta, video: packet.isVideo)
                _ = window.written(UInt32(i + 2))
                _ = try window.acknowledge(UInt32(i + 2), at: started + 0.01)
                started += window.remaining(at: started)
            }
            XCTAssertEqual(idrs, 1)
            let charge = bytes.reduce(0, +)
            XCTAssertGreaterThanOrEqual(started - 2 + 0.00001, Double(charge) / (4096 * 125))
            print("Synthetic 1080p slide hint=\(hint) packetBytes=\(bytes) total=\(charge) pacedMs=\(Int((started - 2) * 1000))")
        }
    }

    func testGestureOnlyAdvancesAutoAfterLosslessCopyAndDrainChecks() async throws {
        let base = try MacTestPicture.motion(0), next = try MacTestPicture.motion(1)
        for (strategy, cadence, rate, dict, region, hint, useAVC) in [
            (PCStrategy.auto, MacStreamCadence.smooth, 4096, true, false, true, true),
            (.auto, .smooth, 4096, true, false, false, false),
            (.auto, .smooth, 4096, true, true, true, false),
            (.auto, .smooth, 4096, false, false, true, false),
            (.auto, .standard, 4096, true, false, true, false),
            (.office, .smooth, 4096, true, false, true, false),
            (.auto, .smooth, 1024, true, false, true, false)
        ] {
            let encoder = MacFrameEncoder(rateKbps: rate, strategy: strategy, dictionary: dict,
                                          regions: region, cadence: cadence)
            let first = try await encoder.encode(base, sequence: 1, at: 0, motionHint: hint)
            XCTAssertNotNil(first?.jpegCharge)
            if useAVC {
                do {
                    _ = try await encoder.encode(next, sequence: 2, at: 1, motionHint: hint, deltaLimit: 4096)
                    XCTFail("A hint must never cross a pending ACK")
                } catch is MacFrameEncoder.NeedsDrain {}
            }
            let candidate = try await encoder.encode(next, sequence: 2, at: 1, motionHint: hint)
            let packet = try XCTUnwrap(candidate)
            XCTAssertEqual(packet.isVideo, useAVC)
            if useAVC && packet.isVideo {
                XCTAssertEqual(packet.wire[6], 3)
                let decoder = PCDecoder(dictionary: true)
                XCTAssertEqual(try decoder.decode(.h264, packet.wire.dropFirst(5))?.sequence, 2)
            }
        }
        let encoder = MacFrameEncoder(strategy: .auto, dictionary: true, cadence: .smooth)
        _ = try await encoder.encode(MacTestPicture.scrolling(0, width: 928, height: 628), sequence: 1, at: 0)
        let moved = try await encoder.encode(MacTestPicture.scrolling(23, width: 928, height: 628), sequence: 2, at: 1,
                                              motionHint: true)
        XCTAssertTrue(moved?.isScroll == true)
        let edited = try await encoder.encode(MacTestPicture.scrolling(23, width: 928, height: 628, edit: true),
                                              sequence: 3, at: 1.02, motionHint: true)
        XCTAssertEqual(edited?.patches, 1)
        XCTAssertFalse(edited?.isVideo ?? true)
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
