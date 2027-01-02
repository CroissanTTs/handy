import AVFoundation

// One codec per direction per activation. All conversion runs on the serial
// microphone worker, outside the device callback and the display renderer.
private final class MicBuffers {
    let pcm: AVAudioPCMBuffer
    let compressed: AVAudioCompressedBuffer
    let converter: AVAudioConverter

    init(encode: Bool) throws {
        var asbd = AudioStreamBasicDescription(mSampleRate: 48_000, mFormatID: kAudioFormatOpus,
            mFormatFlags: 0, mBytesPerPacket: 0, mFramesPerPacket: 960, mBytesPerFrame: 0,
            mChannelsPerFrame: 1, mBitsPerChannel: 0, mReserved: 0)
        guard let mono = AVAudioFormat(standardFormatWithSampleRate: 48_000, channels: 1),
              let opus = AVAudioFormat(streamDescription: &asbd),
              let codec = AVAudioConverter(from: encode ? mono : opus, to: encode ? opus : mono),
              let samples = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: 960)
        else { throw PCMicWire.Failure.unavailable }
        codec.primeMethod = .none
        if encode { codec.bitRate = 32_000 }
        converter = codec
        pcm = samples
        compressed = AVAudioCompressedBuffer(format: opus, packetCapacity: 1, maximumPacketSize: 1_275)
    }

    func convert(_ source: AVAudioBuffer, into destination: AVAudioBuffer) throws {
        var supplied = false
        var error: NSError?
        let status = converter.convert(to: destination, error: &error) { _, state in
            if supplied { state.pointee = .noDataNow; return nil }
            supplied = true
            state.pointee = .haveData
            return source
        }
        guard error == nil, supplied, status == .haveData || status == .inputRanDry else {
            throw PCMicWire.Failure.invalid
        }
    }
}

final class PCMicEncoder {
    private let buffers: MicBuffers
    init() throws { buffers = try MicBuffers(encode: true) }

    func encode(_ samples: [Float]) throws -> Data {
        guard samples.count == PCMicWire.samples, let ch = buffers.pcm.floatChannelData else {
            throw PCMicWire.Failure.invalid
        }
        buffers.pcm.frameLength = 960
        samples.withUnsafeBufferPointer { ch[0].update(from: $0.baseAddress!, count: samples.count) }
        let out = buffers.compressed
        out.packetCount = 0
        out.byteLength = 0
        try buffers.convert(buffers.pcm, into: out)
        guard out.packetCount == 1, (1...PCMicWire.maxPacket).contains(Int(out.byteLength)) else {
            throw PCMicWire.Failure.invalid
        }
        let bytes = Data(bytes: out.data, count: Int(out.byteLength))
        try PCMicWire.validate(bytes)
        return bytes
    }
}

final class PCMicDecoder {
    private let buffers: MicBuffers
    private var first = true
    init() throws { buffers = try MicBuffers(encode: false) }

    func decode(_ packet: Data) throws -> [Float] {
        try PCMicWire.validate(packet)
        let source = buffers.compressed
        guard let description = source.packetDescriptions else { throw PCMicWire.Failure.unavailable }
        packet.copyBytes(to: source.data.assumingMemoryBound(to: UInt8.self), count: packet.count)
        source.byteLength = UInt32(packet.count)
        source.packetCount = 1
        description.pointee = AudioStreamPacketDescription(mStartOffset: 0, mVariableFramesInPacket: 960,
                                                          mDataByteSize: UInt32(packet.count))
        buffers.pcm.frameLength = 0
        try buffers.convert(source, into: buffers.pcm)
        let frames = Int(buffers.pcm.frameLength)
        guard frames == PCMicWire.samples || (first && (480..<PCMicWire.samples).contains(frames)),
              let ch = buffers.pcm.floatChannelData else {
            throw PCMicWire.Failure.invalid
        }
        // Apple's Opus decoder can trim its first 120 samples even with primeMethod .none.
        // Keep the 20 ms timeline. Never expose the unused tail of a reused PCM buffer.
        first = false
        var output = [Float](repeating: 0, count: PCMicWire.samples)
        for index in 0..<frames {
            let value = ch[0][index]
            output[index + PCMicWire.samples - frames] = value.isFinite ? min(1, max(-1, value)) : 0
        }
        return output
    }
}
