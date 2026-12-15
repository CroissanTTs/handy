import XCTest
#if os(macOS)
import AVFoundation
#endif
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

    func testRecognizedBytesJoinBeforeDecodingOrFailWithoutDroppingCharacters() throws {
        // Whisper can split a Chinese character or emoji between two tokens.
        let partial = "公\u{e0e5}\u{e09c}\u{e092}散步\u{e0f0}\u{e09f}\u{e099}\u{e082}"
        XCTAssertEqual(try OfflineSpeech.restoreText(partial), "公園散步🙂")
        XCTAssertEqual(try OfflineSpeech.restoreText("公\u{e0e5}\u{e09b}\u{e0ad}散步"), "公园散步")
        XCTAssertEqual(OfflineSpeech.ChineseScript.original.convert("公園散步🙂"), "公園散步🙂")
        XCTAssertEqual(OfflineSpeech.ChineseScript.simplified.convert("電腦 Hello 🙂"), "电脑 Hello 🙂")
        XCTAssertEqual(OfflineSpeech.ChineseScript.traditional.convert("电脑 Hello 🙂"), "電腦 Hello 🙂")
        XCTAssertEqual(try OfflineSpeech.restoreText(" hello 世界\n"), "hello 世界")
        XCTAssertThrowsError(try OfflineSpeech.restoreText("公\u{e0e5}步"))
        XCTAssertThrowsError(try OfflineSpeech.restoreText("invalid\u{e000}text"))
        XCTAssertThrowsError(try OfflineSpeech.restoreText("  "))
    }

    #if os(macOS)
    /// Optional build check. macOS writes a fixed phrase directly into a temporary
    /// audio file. Never opens an input device, reads the user's recordings or logs text.
    func testOptionalRuntimeRecognizesSyntheticSpeech() throws {
        guard ProcessInfo.processInfo.environment["HANDY_VERIFY_VOICE"] == "1" else {
            throw XCTSkip("Only requested for a prepared offline speech build")
        }
        guard OfflineSpeech.available else { return XCTFail("Offline model resources are missing") }
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let cases = [
            ("Samantha", "Hello world. This is a simple test of the computer.", ["hello", "world", "computer"]),
            ("Tingting", "今天天气很好，我们一起去公园散步。", ["今天天气很好", "一起去公园散步"]),
            ("Tingting", "请打开电脑上的文件，然后保存到桌面。", ["打开电脑", "文件", "桌面"]),
            // The base model may choose 戴 for 带. Require the syllable, never silently skip its bytes.
            ("Tingting", "明天下午三点开会，记得带上电脑。", ["明天下午", "开会", "上电脑"])
        ]
        for (i, (voice, sentence, expected)) in cases.enumerated() {
            let location = folder.appendingPathComponent(String(i) + ".aiff")
            let synth = Process()
            synth.executableURL = URL(fileURLWithPath: "/usr/bin/say")
            synth.arguments = ["-v", voice, "-o", location.path, sentence]
            try synth.run()
            synth.waitUntilExit()
            guard synth.terminationStatus == 0 else { return XCTFail("Synthetic voice unavailable") }
            let file = try AVAudioFile(forReading: location)
            let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: file.processingFormat,
                                                        frameCapacity: AVAudioFrameCount(file.length)))
            try file.read(into: buffer)
            let channel = try XCTUnwrap(buffer.floatChannelData?[0])
            let samples = Array(UnsafeBufferPointer(start: channel, count: Int(buffer.frameLength)))
            let result = try OfflineSpeech.transcribe(samples, rate: file.processingFormat.sampleRate)
            let normalized = OfflineSpeech.ChineseScript.simplified.convert(result.lowercased())
            if i == 3 {
                XCTAssertTrue(normalized.contains("记得带上电脑") || normalized.contains("记得戴上电脑"))
            }
            XCTAssertTrue(expected.allSatisfy { normalized.contains($0) }, "Unexpected synthetic case \(i)")
        }
    }
    #endif
}
