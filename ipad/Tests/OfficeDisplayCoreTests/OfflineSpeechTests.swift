import XCTest
@testable import OfficeDisplayCore

final class OfflineSpeechTests: XCTestCase {
    func testResamplingPreservesDurationAndFrequency() throws {
        for rate in [8000,16000,44100,48000,96000] {
            let samples = (0..<rate).map { Float(sin(Double($0) * .pi * 880 / Double(rate))) }
            let out = try OfflineSpeech.resample(samples, rate: Double(rate))
            XCTAssertEqual(out.count, 16000)
            let crossings = zip(out,out.dropFirst()).filter { $0.0 <= 0 && $0.1 > 0 }.count
            XCTAssertTrue((439...441).contains(crossings))
        }
    }
    func testInvalidAndSilentAudioFailClosed() {
        for rate in [Double.nan, 0, 16000, Double.infinity] {
            XCTAssertThrowsError(try OfflineSpeech.resample([Float](repeating: 0, count: 16000), rate: rate))
        }
        XCTAssertThrowsError(try OfflineSpeech.resample([Float](repeating: .nan, count: 40000), rate: 16000))
    }
}
