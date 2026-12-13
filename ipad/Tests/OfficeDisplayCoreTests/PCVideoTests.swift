import CoreGraphics
import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCVideoTests: XCTestCase {
    private func packets() throws -> [[String: Any]] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("docs/protocol/pc-v3-video.json"))
        let fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        XCTAssertEqual(fixture["schema"] as? Int, 1)
        XCTAssertEqual(fixture["rgb_tolerance"] as? Int, 14)
        return try XCTUnwrap(fixture["packets"] as? [[String: Any]])
    }

    private func wire(_ item: [String: Any]) throws -> Data {
        try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(item["wire_base64"] as? String)))
    }

    private func rgb(_ image: CGImage) throws -> [UInt8] {
        let width = image.width, height = image.height
        let canvas = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue))
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        return Array(UnsafeRawBufferPointer(start: try XCTUnwrap(canvas.data), count: height * canvas.bytesPerRow))
    }

    func testWindowsAccessUnitsAndLosslessRepair() throws {
        let packets = try packets()
        XCTAssertEqual(packets.compactMap { $0["kind"] as? String }, ["H", "H", "H", "H", "H", "F"])
        XCTAssertEqual(packets.compactMap { $0["flags"] as? Int }, [3, 2, 2, 3, 2, 3])
        let decoder = PCDecoder()
        var largestDifference = 0
        for (index, item) in packets.enumerated() {
            let data = try wire(item)
            let header = try OfficeWire.header(data.prefix(5))
            let body = Data(data.dropFirst(5))
            XCTAssertEqual(header.payloadBytes, body.count)
            XCTAssertEqual(String(UnicodeScalar(header.kind.rawValue)), item["kind"] as? String)
            XCTAssertEqual(Int(body[1]), item["flags"] as? Int)
            if header.kind == .h264 {
                let raw = Data(body.dropFirst(19))
                XCTAssertEqual(SHA256.hash(data: raw).hex, item["access_unit_sha256"] as? String)
                let unit = try AVCAccessUnit(raw)
                XCTAssertEqual(unit.types, item["nal_types"] as? [Int])
                XCTAssertEqual(unit.types.filter { $0 == 5 || $0 == 1 }.count, index < 3 ? 4 : 2)
                let coded = try XCTUnwrap(item["coded_size"] as? [Int])
                XCTAssertEqual(coded, index < 3 ? [1280, 720] : [322, 182])
                XCTAssertEqual(unit.isIDR, index == 0 || index == 3)
                if unit.isIDR {
                    let independent = try XCTUnwrap(PCDecoder().decode(header.kind, body))
                    XCTAssertEqual(independent.image.width, index == 0 ? 1280 : 321)
                }
            }
            let frame = try XCTUnwrap(decoder.decode(header.kind, body))
            XCTAssertEqual(Int(frame.sequence), index + 1)
            XCTAssertEqual(Int(frame.sequence), item["sequence"] as? Int)
            XCTAssertEqual([frame.image.width, frame.image.height], item["size"] as? [Int])
            XCTAssertEqual([frame.x, frame.y, frame.visible] as NSArray, item["cursor"] as? NSArray)
            let pixels = try rgb(frame.image)
            if header.kind == .tiles {
                var raw = Data()
                for i in stride(from: 0, to: pixels.count, by: 4) { raw.append(contentsOf: pixels[i..<(i + 3)]) }
                XCTAssertEqual(SHA256.hash(data: raw).hex, item["rgb8_sha256"] as? String)
                XCTAssertNil(decoder.hardwareVideo)
                continue
            }
            let samples = try XCTUnwrap(item["rgb_samples"] as? [[Int]])
            XCTAssertEqual(samples.count, 4)
            for point in samples {
                let offset = (point[1] * frame.image.width + point[0]) * 4
                for channel in 0..<3 {
                    let difference = abs(Int(pixels[offset + channel]) - point[2 + channel])
                    XCTAssertLessThanOrEqual(difference, 14, "frame \(index+1), sample \(point), channel \(channel)")
                    largestDifference = max(largestDifference, difference)
                }
            }
            print("PC synthetic AVC #\(frame.sequence), \(frame.image.width)x\(frame.image.height), hardware=\(String(describing: decoder.hardwareVideo))")
        }
        print("PC synthetic AVC maximum RGB channel difference: \(largestDifference)")
    }

    func testRejectsIncompleteOrJoinedPicturesAndDimensionMismatch() throws {
        let packets = try packets()
        let first = try Data(wire(packets[0]).dropFirst(5))
        let second = try Data(wire(packets[1]).dropFirst(5))
        let raw = Data(second.dropFirst(19))
        XCTAssertThrowsError(try AVCAccessUnit(raw + raw))
        XCTAssertThrowsError(try AVCAccessUnit(raw + Data([0, 0, 1])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([0, 0, 1, 0xe5, 0x80])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([0, 0, 0, 1, 0x67, 1, 2, 3])))
        XCTAssertThrowsError(try AVCAccessUnit(Data([2, 1, 3]) + raw))
        XCTAssertThrowsError(try PCDecoder().decode(.h264, second))
        XCTAssertThrowsError(try PCDecoder().decode(.h264, first.dropLast()))
        var mismatch = first
        mismatch[7] = 20
        XCTAssertThrowsError(try PCDecoder().decode(.h264, mismatch))
        var fragment = first
        fragment[1] = 1
        XCTAssertThrowsError(try PCDecoder().decode(.h264, fragment))
        var missingHeaders = second
        missingHeaders[1] = 3
        XCTAssertThrowsError(try PCDecoder().decode(.h264, missingHeaders))
    }

    func testDamagedPredictionAsksOnceAndWaitsForCanvasReset() throws {
        let payloads = try packets().map { try Data(wire($0).dropFirst(5)) }
        let media = PCMediaStream(video: true)
        guard case .frame(let first) = try media.consume(.h264, payloads[0], geometry: (1280, 720)) else {
            return XCTFail("Missing keyframe")
        }
        XCTAssertEqual(first.sequence, 1)
        guard case .repair = try media.consume(.h264, payloads[1].dropLast(), geometry: (1280, 720))
        else { return XCTFail("Must request video_error") }
        XCTAssertNil(media.hardwareVideo)
        for packet in payloads[2...4] {
            guard case .waiting = try media.consume(.h264, packet, geometry: (321, 181))
            else { return XCTFail("No ACK for stale video") }
        }
        var delta = payloads[5]
        delta[1] = 2
        guard case .waiting = try media.consume(.tiles, delta, geometry: (321, 181))
        else { return XCTFail("Do not apply a delta to a lost reference") }
        guard case .frame(let restored) = try media.consume(.tiles, payloads[5], geometry: (321, 181))
        else { return XCTFail("Reset was not applied") }
        XCTAssertEqual(restored.sequence, 6)
        XCTAssertEqual(restored.image.width, 321)
        let office = PCMediaStream(video: false)
        guard case .repair = try office.consume(.h264, payloads[0], geometry: (1280, 720))
        else { return XCTFail("Office mode must decline unsolicited AVC") }
        guard case .waiting = try office.consume(.h264, payloads[1], geometry: (1280, 720))
        else { return XCTFail("Must not flood with video_error") }
    }
}
