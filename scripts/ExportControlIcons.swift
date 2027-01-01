// From the repository root, with the same -j1 limit as the app:
// xcrun swiftc -j1 -D HANDY_CONTROL_PROOF AppleApp/Handy/HandyGlyph.swift scripts/ExportControlIcons.swift -o .tmp/export-controls
// .tmp/export-controls --write   (omit --write to verify the shared SVG)
import Foundation
import CoreGraphics

@main
enum ExportControlIcons {
    static func commands(_ path: CGPath) -> String {
        var output = ""
        path.applyWithBlock { entry in
            let points = entry.pointee.points
            let (kind, count): (String, Int)
            switch entry.pointee.type {
            case .moveToPoint: (kind, count) = ("M", 1)
            case .addLineToPoint: (kind, count) = ("L", 1)
            case .addQuadCurveToPoint: (kind, count) = ("Q", 2)
            case .addCurveToPoint: (kind, count) = ("C", 3)
            case .closeSubpath: (kind, count) = ("Z", 0)
            @unknown default: fatalError("Unsupported path command")
            }
            func format(_ value: CGFloat) -> String {
                String(format: "%.3f", Double(value))
                    .replacingOccurrences(of: #"\.?0+$"#, with: "", options: .regularExpression)
            }
            output += kind + (0..<count).map { "\(format(points[$0].x)) \(format(points[$0].y))" }.joined(separator: " ")
        }
        return output
    }

    static func main() throws {
        let url = URL(fileURLWithPath: "docs/collaboration/handy-design-v2-icons.svg")
        let marks = HandyControl.allCases
        precondition(marks.count == 20)
        let bounds = CGRect(x: 0, y: 0, width: 24, height: 24)
        var paths = Set<String>()
        var svg = """
        <svg xmlns="http://www.w3.org/2000/svg" width="720" height="432" viewBox="0 0 720 432">
          <title>Handy · 移动端控制图标</title>
          <desc>24 × 24. Use currentColor for the outline and --accent for the detail. Each symbol is a separate icon.</desc>
          <defs>
        """
        for mark in marks {
            let art = mark.art
            let line = commands(art.line), ink = commands(art.ink), accent = commands(art.accent)
            let width = art.lineWidth
            let box = art.line.copy(strokingWithWidth: width, lineCap: .round, lineJoin: .round, miterLimit: 1)
                .boundingBoxOfPath.union(art.ink.boundingBoxOfPath).union(art.accent.boundingBoxOfPath)
            guard bounds.contains(box), box.height >= 12, box.width >= 7, !line.isEmpty,
                  paths.insert(line + ink + accent).inserted else {
                fatalError("Invalid or duplicated \(mark.rawValue), ink bounds \(box)")
            }
            svg += "\n    <symbol id=\"\(mark.rawValue)\" viewBox=\"0 0 24 24\">"
            svg += "\n      <path fill=\"none\" stroke=\"currentColor\" stroke-width=\"\(width)\" stroke-linecap=\"round\" stroke-linejoin=\"round\" d=\"\(line)\"/>"
            if !ink.isEmpty { svg += "\n      <path fill=\"currentColor\" d=\"\(ink)\"/>" }
            if !accent.isEmpty {
                let rule = mark == .virtualKeyboard ? "evenodd" : "nonzero"
                svg += "\n      <path fill=\"var(--accent,currentColor)\" fill-rule=\"\(rule)\" d=\"\(accent)\"/>"
            }
            svg += "\n    </symbol>"
        }
        svg += "\n  </defs>"
        for (row, colors) in [("#FCFBF8", "#222321", "#A94320"), ("#222326", "#F1F0ED", "#FFB45F"),
                              ("#362C22", "#FFB45F", "#FFB45F")].enumerated() {
            svg += "\n  <g color=\"\(colors.1)\" style=\"--accent:\(colors.2)\" transform=\"translate(0 \(row * 144))\">"
            svg += "\n    <rect width=\"720\" height=\"144\" fill=\"\(colors.0)\"/>"
            for (index, icon) in marks.enumerated() {
                let x = 18 + (index % 10) * 72, y = 18 + (index / 10) * 72
                svg += "\n    <use href=\"#\(icon.rawValue)\" x=\"\(x)\" y=\"\(y)\" width=\"36\" height=\"36\"/>"
            }
            svg += "\n  </g>"
        }
        svg += "\n</svg>\n"
        if CommandLine.arguments.contains("--write") { try svg.write(to: url, atomically: true, encoding: .utf8) }
        guard try String(contentsOf: url, encoding: .utf8) == svg else { fatalError("Regenerate the shared icons") }
        print("Handy \(marks.count) distinct control glyphs, round caps, 24 × 24 bounds and exact SVG parity passed")
    }
}
