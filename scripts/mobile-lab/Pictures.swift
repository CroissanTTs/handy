// Only synthetic, precomputed assets. This target never imports ScreenCaptureKit.
#if os(macOS)
import CoreGraphics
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
    private let icons, rows, texture: Pixels?
    private let sprites: [Pixels]
    private let film: SceneTable.Film?
    private var started: Double?
    let sourceHz: Int
    private let color = CGColorSpace(name: CGColorSpace.sRGB)!
    var marker: UInt32 = 0xff0000ff

    init(_ dir: URL, _ scenario: String) throws {
        scene = scenario
        sourceHz = ["source60", "trial60"].contains(scenario) ? 60 : 30
        let assets = try JSONDecoder().decode(SceneTable.self, from: Data(contentsOf: dir.appendingPathComponent("scene.json")))
        guard sourceHz == 30 || assets.icons >= 19*sourceHz else { throw LabError.invalid }
        table = assets
        let window = scenario == "window" || scenario == "weak"
        let video = window || scenario == "full"
        base = try Pixels(dir, window ? "still" : "editor", 1920, 1080)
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

    func restart() { started = nil }

    func capture() throws -> HostPicture {
        let now = labClock()
        if started == nil { started = now }
        let tick = max(0, Int((now - started!) * Double(sourceHz)))
        let data = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.noneSkipFirst.rawValue
        guard let context = CGContext(data: nil, width: 1920, height: 1080, bitsPerComponent: 8, bytesPerRow: 7680,
                                      space: color, bitmapInfo: data), let bytes = context.data else { throw LabError.invalid }
        let pixels = bytes.assumingMemoryBound(to: UInt32.self)
        if scene != "full" { base.draw(pixels, x: 0, y: 0) }
        if let film, let texture {
            let full = scene == "full"
            let videoTick = tick - (full ? 0 : 240)
            if full || (0..<210).contains(videoTick) {
                let frame = film.frames[videoTick % film.frames.count]
                let x = (1920-film.w)*2/3, y = (1080-film.h)/2
                texture.draw(pixels, x: x, y: y, dx: frame[0], dy: frame[1])
                for (i, sprite) in sprites.enumerated() {
                    sprite.draw(pixels, x: x+frame[2+i*2], y: y+frame[3+i*2], sprite: true)
                }
            }
        } else if let icons, let rows {
            icons.draw(pixels, x: 1864, y: 9, index: tick % table.icons)
            rows.draw(pixels, x: table.x, y: table.y, index: (tick*8/sourceHz) % table.rows)
        }
        if scene == "echo" || scene == "link" {
            for y in 0..<64 { (pixels + y*1920).update(repeating: marker, count: 64) }
        }
        guard let image = context.makeImage() else { throw LabError.invalid }
        return HostPicture(image: image, cursor: nil)
    }
}
#endif
