import Foundation
#if canImport(HandyWhisperRuntime)
import HandyWhisperRuntime
#endif

/// Audio and model data remain local. Only the reviewed string enters a PC session.
public enum OfflineSpeech {
    public static var available: Bool {
        #if canImport(HandyWhisperRuntime)
        return ["base-encoder.int8.onnx","base-decoder.int8.onnx","base-tokens-utf8.txt"].allSatisfy {
            Bundle.module.url(forResource: $0, withExtension: nil, subdirectory: "VoiceAssets") != nil
        }
        #else
        return false
        #endif
    }

    public enum ChineseScript: String, CaseIterable, Sendable {
        case original = "保留原字"
        case simplified = "简体"
        case traditional = "繁体"

        public func convert(_ text: String) -> String {
            guard self != .original else { return text }
            let rule = StringTransform(self == .simplified ? "Hant-Hans" : "Hans-Hant")
            return text.applyingTransform(rule, reverse: false) ?? text
        }
    }

    public enum Failure: Error { case unavailable, invalidAudio, empty }

    /// Bounded box filtering for the built-in mic's 44.1/48 kHz float samples.
    public static func resample(_ input: [Float], rate: Double) throws -> [Float] {
        guard rate.isFinite, (8000...192000).contains(rate), input.count >= Int(rate * 0.2),
              input.count <= Int(rate * 25), input.allSatisfy(\.isFinite),
              let low = input.min(), let high = input.max(), high-low > 0.0048
        else { throw Failure.invalidAudio }
        if rate == 16000 { return input }
        let step = rate / 16000
        let size = min(400000, Int(Double(input.count) / step))
        var samples = [Float]()
        samples.reserveCapacity(size)
        for i in 0..<size {
            let start = Double(i) * step, end = Double(i+1) * step
            var sum = 0.0
            for j in Int(start)..<min(input.count, Int(end.rounded(.up))) {
                let weight = min(end, Double(j+1)) - max(start, Double(j))
                sum += weight * Double(input[j])
            }
            samples.append(Float(sum / step))
        }
        return samples
    }

    /// Rejoin the partial bytes escaped at build time by apple_vocabulary.
    /// A malformed result must not be sent with silently missing characters.
    static func restoreText(_ message: String) throws -> String {
        var bytes: [UInt8] = []
        for scalar in message.unicodeScalars {
            if (0xe000..<0xe100).contains(scalar.value) {
                bytes.append(UInt8(scalar.value - 0xe000))
            } else {
                bytes.append(contentsOf: scalar.utf8)
            }
        }
        guard !bytes.contains(0), let restored = String(bytes: bytes, encoding: .utf8) else { throw Failure.empty }
        let trimmed = restored.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.utf8.count <= 16384 else { throw Failure.empty }
        return trimmed
    }

    public static func transcribe(_ input: [Float], rate: Double) throws -> String {
        let samples = try resample(input, rate: rate)
        #if canImport(HandyWhisperRuntime)
        func asset(_ name: String) throws -> String {
            guard let url = Bundle.module.url(forResource: name, withExtension: nil, subdirectory: "VoiceAssets")
            else { throw Failure.unavailable }
            return url.path
        }
        let encoder = try asset("base-encoder.int8.onnx")
        let decoder = try asset("base-decoder.int8.onnx")
        let tokens = try asset("base-tokens-utf8.txt")
        // Keep every C string alive until the constructor has copied the config.
        let paths = [encoder, decoder, tokens, "", "transcribe", "whisper", "cpu", "greedy_search"]
        let strings = paths.map { $0.withCString { strdup($0) } }
        defer { strings.forEach { free($0) } }
        guard !strings.contains(where: { $0 == nil }) else { throw Failure.unavailable }
        let p = strings.map { UnsafePointer<CChar>($0!) }
        var config = SherpaOnnxOfflineRecognizerConfig()
        config.feat_config.sample_rate = 16000
        config.feat_config.feature_dim = 80
        config.model_config.whisper.encoder = p[0]
        config.model_config.whisper.decoder = p[1]
        config.model_config.tokens = p[2]
        config.model_config.whisper.language = p[3]
        config.model_config.whisper.task = p[4]
        config.model_config.whisper.tail_paddings = -1
        config.model_config.model_type = p[5]
        config.model_config.provider = p[6]
        // One CPU worker, shared across windows by the serial inference actor.
        config.model_config.num_threads = 1
        config.decoding_method = p[7]
        guard let recognizer = SherpaOnnxCreateOfflineRecognizer(&config) else { throw Failure.unavailable }
        defer { SherpaOnnxDestroyOfflineRecognizer(recognizer) }
        guard let stream = SherpaOnnxCreateOfflineStream(recognizer) else { throw Failure.unavailable }
        defer { SherpaOnnxDestroyOfflineStream(stream) }
        samples.withUnsafeBufferPointer {
            SherpaOnnxAcceptWaveformOffline(stream, 16000, $0.baseAddress, Int32($0.count))
        }
        SherpaOnnxDecodeOfflineStream(recognizer, stream)
        guard let result = SherpaOnnxGetOfflineStreamResult(stream) else { throw Failure.empty }
        defer { SherpaOnnxDestroyOfflineRecognizerResult(result) }
        guard let ptr = result.pointee.text, let value = String(validatingUTF8: ptr) else { throw Failure.empty }
        return try restoreText(value)
        #else
        _ = samples
        throw Failure.unavailable
        #endif
    }
}
