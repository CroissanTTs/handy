// Only synthetic, precomputed assets. This target never imports ScreenCaptureKit.
#if os(macOS)
import CoreGraphics
import CryptoKit
import Foundation

private struct SceneTable: Decodable {
    struct Film: Decodable {
        let w, h: Int
        let radii: [Int]
        let frames: [[Int]]
    }
    let x, y, width, height, icons, rows: Int
    let film: [String: Film]
}

private struct Pixels {
    let data: Data
    let width, height: Int

    init(_ dir: URL, _ name: String, _ w: Int, _ h: Int, count: Int = 1) throws {
        data = try Data(contentsOf: dir.appendingPathComponent(name), options: .mappedIfSafe)
        guard data.count == w*h*4*count else { throw LabError.invalid }
        width = w
        height = h
    }

    /// Move a full-resolution editor fragment over a stationary desktop.
    func drawWindow(_ output: UnsafeMutablePointer<UInt32>, x: Int, y: Int) {
        let w = 1024, h = 640
        precondition(width == 1920 && height == 1080 && x >= 0 && y >= 0 && x+w <= width && y+h <= height)
        data.withUnsafeBytes { bytes in
            let source = bytes.baseAddress!.assumingMemoryBound(to: UInt32.self)
            for j in 0..<h {
                (output + (y+j)*width + x).update(from: source + j*width, count: w)
            }
        }
    }

    func draw(_ output: UnsafeMutablePointer<UInt32>, x: Int, y: Int,
              index: Int = 0, dx: Int = 0, dy: Int = 0, sprite: Bool = false) {
        data.withUnsafeBytes { bytes in
            let source = bytes.baseAddress!.assumingMemoryBound(to: UInt32.self) + index*width*height
            for j in max(0, -y)..<min(height, 1080-y) {
                let row = source + ((j+height-dy) % height)*width
                let target = output + (y+j)*1920 + x
                if sprite {
                    for i in max(0,-x)..<min(width,1920-x) where row[i] >> 24 == 255 {
                        target[i] = row[i]
                    }
                } else {
                    if dx > 0 { target.update(from: row + width - dx, count: dx) }
                    (target+dx).update(from: row, count: width-dx)
                }
            }
        }
    }
}

@MainActor
final class Pictures {
    private let scene: String
    private let table: SceneTable
    private let base: Pixels
    private let icons, rows, texture, windowImage: Pixels?
    private let sprites: [Pixels]
    private let film: SceneTable.Film?
    private var started: Double?
    let sourceHz: Int
    private let color = CGColorSpace(name: CGColorSpace.sRGB)!
    var marker: UInt32 = 0xff0000ff
    // Only the opt-in full-screen input fixture paints a sequence marker.
    var videoClick: Int?
    private var stillImage: CGImage?
    private var prepared = [CGImage]()
    private(set) var preparedDigest: String?
    var pointerX = 0
    var movingPointer: Bool { scene == "pointer60" }
    var pointer: CGPoint? { movingPointer ? CGPoint(x: pointerX, y: 540) : nil }

    init(_ dir: URL, _ scenario: String) throws {
        scene = scenario
        sourceHz = ["source60", "trial60", "full60", "scroll60", "drag60", "echo60", "pointer60"].contains(scenario) ? 60 : 30
        let assets = try JSONDecoder().decode(SceneTable.self, from: Data(contentsOf: dir.appendingPathComponent("scene.json")))
        guard sourceHz == 30 || assets.icons >= 19*sourceHz else { throw LabError.invalid }
        table = assets
        let window = scenario == "window" || scenario == "weak"
        let video = window || scenario == "full" || scenario == "full60"
        let drag = scenario == "drag60"
        base = try Pixels(dir, window || drag ? "still" : "editor", 1920, 1080)
        windowImage = try drag ? Pixels(dir, "editor", 1920, 1080) : nil
        icons = try window ? nil : Pixels(dir, "icons", 48, 48, count: assets.icons)
        rows = try window ? nil : Pixels(dir, "rows", assets.width, assets.height, count: assets.rows)
        let name = window ? "window" : "full"
        film = video ? assets.film[name] : nil
        if video, let film {
            texture = try Pixels(dir, name+"-texture", film.w, film.h)
            sprites = try film.radii.enumerated().map { i, r in
                try Pixels(dir, name+"-"+String(i), 2*r+1, 2*r+1)
            }
        } else {
            guard !video else { throw LabError.invalid }
            texture = nil
            sprites = []
        }
    }

    /// Same trajectory and speed as scenes.py at twice the temporal resolution.
    /// Keep its original table for the 30 Hz reference and the window clip.
    private func smoothFilm(_ film: SceneTable.Film, _ tick: Int) -> [Int] {
        let t = Double(tick) / 60, w = Double(film.w), h = Double(film.h)
        var values = [Int((t * w * 0.16).rounded(.toNearestOrEven)) % film.w,
                      Int((t * h * 0.09).rounded(.toNearestOrEven)) % film.h]
        for (i, radius) in film.radii.enumerated() {
            let x = w * (0.50 + 0.39 * sin(1.3 * t + Double(i)))
            let y = h * (0.50 + 0.33 * cos(2.1 * t + Double(i) * 1.3))
            values.append(Int(x.rounded(.toNearestOrEven)) - radius)
            values.append(Int(y.rounded(.toNearestOrEven)) - radius)
        }
        return values
    }

    /// W-028 uses the same sixteen opaque images, bouncing over a 30-tick
    /// period without repeating either endpoint. Prepare and hash them before
    /// opening the loopback listener. Never charge generation to one sender.
    func prepareMotion(height: Int = 1080) throws {
        guard scene == "full60", prepared.isEmpty, started == nil, [720, 900, 1080].contains(height)
        else { throw LabError.invalid }
        var digest = SHA256()
        var rgb = Data(count: 1920 * 1080 * 3)
        for tick in 0..<16 {
            let image = try render(tick)
            guard let bytes = image.dataProvider?.data, image.bytesPerRow == 7680,
                  CFDataGetLength(bytes) == 7680 * 1080, let source = CFDataGetBytePtr(bytes)
            else { throw LabError.invalid }
            withExtendedLifetime(bytes) {
                rgb.withUnsafeMutableBytes { (data: UnsafeMutableRawBufferPointer) in
                    let out = data.bindMemory(to: UInt8.self)
                    for i in 0..<(1920 * 1080) {
                        out[3*i] = source[4*i+2]
                        out[3*i+1] = source[4*i+1]
                        out[3*i+2] = source[4*i]
                    }
                }
            }
            digest.update(data: rgb)
            // The digest always identifies the original W-028 source. Match
            // the Mac's 16:9 output options without timing the offline resize.
            if height == 1080 {
                prepared.append(image)
            } else {
                let width = height * 16 / 9
                let info = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue
                guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                              bytesPerRow: width * 4, space: color, bitmapInfo: info)
                else { throw LabError.invalid }
                context.interpolationQuality = .high
                context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
                guard let scaled = context.makeImage() else { throw LabError.invalid }
                prepared.append(scaled)
            }
        }
        // The standalone source verifier does not link PC pairing code.
        preparedDigest = digest.finalize().map { String(format: "%02x", $0) }.joined()
    }

    func restart() { started = nil }

    func capture() throws -> HostPicture {
        if let stillImage { return HostPicture(image: stillImage, cursor: pointer) }
        let now = labClock()
        if started == nil { started = now }
        let tick = max(0, Int((now - started!) * Double(sourceHz)))
        let phase = tick % 30
        let image = try prepared.isEmpty ? render(tick) : prepared[min(phase, 30 - phase)]
        if movingPointer { stillImage = image }
        return HostPicture(image: image, cursor: pointer)
    }

    func render(_ tick: Int) throws -> CGImage {
        let data = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue
        guard let context = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8, bytesPerRow: 7680,
                                      space: color, bitmapInfo: data), let bytes = context.data else { throw LabError.invalid }
        let pixels = bytes.assumingMemoryBound(to: UInt32.self)
        let full = scene == "full" || scene == "full60"
        if !full {
            let shift = scene == "scroll60" ? (tick * 9) % 1080 : 0
            base.draw(pixels, x: 0, y: 0, dy: shift)
        }
        if let film, let texture {
            let videoTick = tick - (full ? 0 : 240)
            if full || (0..<210).contains(videoTick) {
                let frame = scene == "full60" ? smoothFilm(film, videoTick)
                    : film.frames[videoTick % film.frames.count]
                let x = (1920-film.w)*2/3, y = (1080-film.h)/2
                texture.draw(pixels, x: x, y: y, dx: frame[0], dy: frame[1])
                for (i, sprite) in sprites.enumerated() {
                    sprite.draw(pixels, x: x+frame[2+i*2], y: y+frame[3+i*2], sprite: true)
                }
            }
        } else if let windowImage {
            let t = Double(tick) / 60
            windowImage.drawWindow(pixels, x: 448 + Int(397 * sin(t * 1.4)), y: 220 + Int(170 * cos(t * 1.9)))
        } else if scene != "scroll60", !movingPointer, let icons, let rows {
            icons.draw(pixels, x: 1864, y: 9, index: tick % table.icons)
            rows.draw(pixels, x: table.x, y: table.y, index: (tick*8/sourceHz) % table.rows)
        }
        if scene == "echo" || scene == "echo60" || scene == "link" {
            for y in 0..<64 { (pixels + y*1920).update(repeating: marker, count: 64) }
        }
        if let videoClick {
            guard scene == "full60", (0...40).contains(videoClick) else { throw LabError.invalid }
            // Six bits of ordinal plus fixed black and white reference cells.
            for cell in 0..<8 {
                let white = (videoClick | 128) & (1 << cell) != 0
                let top = (cell / 4) * 32
                for y in top..<(top + 32) {
                    (pixels + y * 1920 + (cell % 4) * 16).update(repeating: white ? 0xffffffff : 0xff000000,
                                                                count: 16)
                }
            }
        }
        guard let image = context.makeImage() else { throw LabError.invalid }
        return image
    }
}
#endif
