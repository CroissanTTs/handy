// From the repository root, run "nice -n 17 swift -j 1 scripts/ExportAppleIcons.swift".
// Package the existing transparent Handy mark, retaining the 68% design
// width. Only macOS needs a rounded tile and transparent outside corners.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

private struct IconSet: Decodable {
    struct Slot: Decodable {
        let size, scale, filename: String
        var pixels: Int {
            let points = Double(size.split(separator: "x")[0])!
            return Int(points * Double(scale.dropLast())!)
        }
    }
    let images: [Slot]
}

private enum ExportError: Error { case drawing, invalidSlot, packing }

private func export() throws {
    let app = URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("AppleApp")
    let catalog = app.appendingPathComponent("Mobile.xcassets/AppIcon.appiconset")
    let data = try Data(contentsOf: catalog.appendingPathComponent("Contents.json"))
    let slots = try JSONDecoder().decode(IconSet.self, from: data).images
    let source = app.appendingPathComponent("Brand/mark-graphite.png")
    guard let src = CGImageSourceCreateWithURL(source as CFURL, nil),
          let mark = CGImageSourceCreateImageAtIndex(src, 0, nil),
          let rgb = CGColorSpace(name: CGColorSpace.sRGB) else { throw ExportError.drawing }
    let files = FileManager.default
    let folder = files.temporaryDirectory.appendingPathComponent("HandyIcons-" + UUID().uuidString)
    let iconset = folder.appendingPathComponent("Handy.iconset")
    try files.createDirectory(at: iconset, withIntermediateDirectories: true)
    defer { try? files.removeItem(at: folder) }

    func tile(_ size: Int, mac: Bool, to url: URL) throws {
        let alpha: CGImageAlphaInfo = mac ? .premultipliedLast : .noneSkipLast
        guard let canvas = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                                     bytesPerRow: size * 4, space: rgb, bitmapInfo: alpha.rawValue),
              let output = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)
        else { throw ExportError.drawing }
        let outer = CGRect(x: 0, y: 0, width: size, height: size)
        let margin = mac ? (outer.width * 0.05).rounded(.down) : 0
        let rect = outer.insetBy(dx: margin, dy: margin)
        canvas.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
        if mac {
            let radius = rect.width * 0.23
            canvas.addPath(CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil))
            canvas.fillPath()
        } else { canvas.fill(rect) }
        let inset = rect.width * 0.16
        canvas.interpolationQuality = .high
        canvas.draw(mark, in: rect.insetBy(dx: inset, dy: inset))
        guard let image = canvas.makeImage() else { throw ExportError.drawing }
        CGImageDestinationAddImage(output, image, nil)
        guard CGImageDestinationFinalize(output) else { throw ExportError.packing }
    }

    for slot in slots {
        let name = slot.filename
        guard name.hasPrefix("Handy-"), name.hasSuffix(".png"), !name.contains("/"),
              (16...1024).contains(slot.pixels) else { throw ExportError.invalidSlot }
        try tile(slot.pixels, mac: false, to: folder.appendingPathComponent(name))
    }
    for points in [16, 32, 128, 256, 512] {
        for scale in [1, 2] {
            let name = "icon_\(points)x\(points)" + (scale == 2 ? "@2x" : "") + ".png"
            try tile(points * scale, mac: true, to: iconset.appendingPathComponent(name))
        }
    }
    let tool = Process()
    let result = folder.appendingPathComponent("Handy.icns")
    tool.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
    tool.arguments = ["-c", "icns", "-o", result.path, iconset.path]
    try tool.run()
    tool.waitUntilExit()
    guard tool.terminationStatus == 0 else { throw ExportError.packing }
    for slot in slots {
        try Data(contentsOf: folder.appendingPathComponent(slot.filename))
            .write(to: catalog.appendingPathComponent(slot.filename), options: .atomic)
    }
    try Data(contentsOf: result).write(to: app.appendingPathComponent("Handy.icns"), options: .atomic)
    print("Exported \(slots.count) AppIcon slots and 10 macOS representations")
}

try export()
