import Foundation
import zlib

/// Existing handy-pc-tiles-v1 format. A new zlib stream per RGB patch,
/// at most one previously transmitted tile as the preset dictionary.
enum PCTileCodec {
    static let name = "dict-v1"
    static let independent = 257
    static let maxRGB = 64 * 64 * 3
    private static let overhead = 128

    static func unpack(_ data: Data, size: Int, basis: Data?) throws -> Data {
        let invalid = PCDecoder.Failure.tile
        guard (1...maxRGB).contains(size), (6...size + overhead).contains(data.count),
              (data.dropFirst().first! & 0x20 != 0) == (basis != nil),
              basis.map({ (1...maxRGB).contains($0.count) }) ?? true else { throw invalid }
        var stream = z_stream()
        guard inflateInit_(&stream, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK else { throw invalid }
        defer { inflateEnd(&stream) }
        // One sentinel byte distinguishes an exact tile from a longer stream.
        var result = Data(count: size + 1)
        try result.withUnsafeMutableBytes { (output: UnsafeMutableRawBufferPointer) in
            try data.withUnsafeBytes { (input: UnsafeRawBufferPointer) in
                stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: Bytef.self).baseAddress!)
                stream.avail_in = uInt(input.count)
                stream.next_out = output.bindMemory(to: Bytef.self).baseAddress!
                stream.avail_out = uInt(output.count)
                var status = inflate(&stream, Z_FINISH)
                if let basis {
                    // inflateSetDictionary also verifies the stream's Adler-32 dictionary ID.
                    guard status == Z_NEED_DICT, basis.withUnsafeBytes({ bytes in
                        inflateSetDictionary(&stream, bytes.bindMemory(to: Bytef.self).baseAddress, uInt(bytes.count))
                    }) == Z_OK else { throw invalid }
                    status = inflate(&stream, Z_FINISH)
                }
                guard status == Z_STREAM_END, stream.avail_in == 0, stream.avail_out == 1 else { throw invalid }
            }
        }
        result.removeLast()
        return result
    }

    #if os(macOS)
    /// A lossy signature of adjacent RGB pairs, used only to select one additional
    /// zlib basis. Equality of two signatures can never create a cache reference.
    struct Pattern {
        private var bits = [UInt64](repeating: 0, count: 16)

        init(_ raw: Data) {
            raw.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
                let ptr = bytes.bindMemory(to: Bytef.self).baseAddress!
                for offset in stride(from: 0, to: bytes.count - 3, by: 3) {
                    let key = Int(crc32(0, ptr + offset, 6) & 1023)
                    bits[key >> 6] |= 1 << (key & 63)
                }
            }
        }

        func distance(to other: Pattern) -> Int {
            var total = 0
            for i in bits.indices { total += (bits[i] ^ other.bits[i]).nonzeroBitCount }
            return total
        }
    }

    static func pack(_ raw: Data, basis: Data?) throws -> Data {
        let invalid = PCDecoder.Failure.tile
        guard (1...maxRGB).contains(raw.count),
              basis.map({ (1...maxRGB).contains($0.count) }) ?? true else { throw invalid }
        var stream = z_stream()
        guard deflateInit_(&stream, 5, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size)) == Z_OK else { throw invalid }
        defer { deflateEnd(&stream) }
        if let basis {
            guard basis.withUnsafeBytes({ bytes in
                deflateSetDictionary(&stream, bytes.bindMemory(to: Bytef.self).baseAddress, uInt(bytes.count))
            }) == Z_OK else { throw invalid }
        }
        var result = Data(count: raw.count + overhead)
        try result.withUnsafeMutableBytes { (output: UnsafeMutableRawBufferPointer) in
            try raw.withUnsafeBytes { (input: UnsafeRawBufferPointer) in
                stream.next_in = UnsafeMutablePointer(mutating: input.bindMemory(to: Bytef.self).baseAddress!)
                stream.avail_in = uInt(input.count)
                stream.next_out = output.bindMemory(to: Bytef.self).baseAddress!
                stream.avail_out = uInt(output.count)
                guard deflate(&stream, Z_FINISH) == Z_STREAM_END, stream.avail_in == 0 else { throw invalid }
            }
        }
        result.removeLast(Int(stream.avail_out))
        return result
    }
    #endif
}
