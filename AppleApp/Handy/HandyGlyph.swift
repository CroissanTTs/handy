#if os(iOS) || HANDY_CONTROL_PROOF
import CoreGraphics

/// The app and the shared V2 SVG use these same 24 pt paths. A small
/// diagonal cut and a warm accent pick up the overlapping cards in the mark.
enum HandyControl: String, CaseIterable {
    case picture, mouse, input, shortcuts, virtualKeyboard, voice, hideKeyboard, showKeyboard, pointRight, pointLeft
    case search, control, copy, paste, tab, enter, left, right, up, down

    struct Art {
        let line: CGPath
        let ink: CGPath
        let accent: CGPath
        let lineWidth: CGFloat
    }

    private static let drawings = Dictionary(uniqueKeysWithValues: allCases.map { ($0, $0.draw()) })
    var art: Art { Self.drawings[self]! }

    private func draw() -> Art {
        let line = CGMutablePath(), ink = CGMutablePath(), accent = CGMutablePath()
        var width: CGFloat = 1.85
        func box(_ path: CGMutablePath, _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ r: CGFloat) {
            path.addRoundedRect(in: CGRect(x: x, y: y, width: w, height: h), cornerWidth: r, cornerHeight: r)
        }
        func points(_ path: CGMutablePath, _ coords: [(CGFloat, CGFloat)]) {
            path.addLines(between: coords.map { CGPoint(x: $0.0, y: $0.1) })
        }
        func strokeAccent(_ coords: [(CGFloat, CGFloat)], thickness: CGFloat = 2) {
            let path = CGMutablePath()
            points(path, coords)
            accent.addPath(path.copy(strokingWithWidth: thickness, lineCap: .round, lineJoin: .round, miterLimit: 1))
        }
        func keys(_ y: CGFloat, at xs: [CGFloat]) {
            for x in xs { box(ink, x - 1, y - 0.9, 2, 1.8, 0.64) }
        }

        switch self {
        case .picture:
            box(line, 2, 3.2, 20, 13.9, 3)
            points(line, [(12, 17.1), (12, 20.8)])
            points(line, [(7.6, 20.8), (16.4, 20.8)])
            // Opposite corners of the remote viewport.
            strokeAccent([(6, 10.6), (6, 13.2), (9.4, 13.2)], thickness: 1.8)
            strokeAccent([(14.6, 7.1), (18, 7.1), (18, 9.7)], thickness: 1.8)
        case .mouse:
            box(line, 5.1, 2, 13.8, 20, 6.9)
            points(line, [(5.2, 10.3), (8.3, 11.1)])
            points(line, [(15.7, 11.1), (18.8, 10.3)])
            box(accent, 10.75, 5.65, 2.5, 5.35, 1.25)
        case .input:
            box(line, 1.6, 4.5, 20.8, 15, 3.4)
            keys(8.5, at: [5.9, 10, 14.1, 18.2])
            keys(12.1, at: [5.9, 10, 14.1, 18.2])
            box(accent, 7.1, 14.8, 9.8, 1.9, 0.95)
        case .shortcuts:
            // A shortcut keycap crossed by the nib of its editor.
            line.move(to: CGPoint(x: 8.2, y: 19.3))
            line.addLine(to: CGPoint(x: 6, y: 19.3))
            line.addQuadCurve(to: CGPoint(x: 2.5, y: 15.8), control: CGPoint(x: 2.5, y: 19.3))
            line.addLine(to: CGPoint(x: 2.5, y: 6.3))
            line.addQuadCurve(to: CGPoint(x: 6, y: 2.8), control: CGPoint(x: 2.5, y: 2.8))
            line.addLine(to: CGPoint(x: 15.2, y: 2.8))
            line.addQuadCurve(to: CGPoint(x: 18.7, y: 6.3), control: CGPoint(x: 18.7, y: 2.8))
            points(line, [(6.4, 13.4), (11.9, 7.9)])
            points(line, [(7.5, 7.9), (11.9, 7.9), (11.9, 12.3)])
            points(accent, [(10.6, 21.5), (11.5, 17.5), (18.1, 10.9), (21.2, 14), (14.6, 20.6)])
            accent.closeSubpath()
            points(accent, [(19.2, 9.8), (20.1, 8.9)])
            accent.addQuadCurve(to: CGPoint(x: 21.5, y: 8.9), control: CGPoint(x: 20.8, y: 8.2))
            accent.addLine(to: CGPoint(x: 23.2, y: 10.6))
            accent.addQuadCurve(to: CGPoint(x: 23.2, y: 12), control: CGPoint(x: 23.9, y: 11.3))
            accent.addLine(to: CGPoint(x: 22.3, y: 12.9))
            accent.closeSubpath()
        case .virtualKeyboard:
            // Leave space for an actual V cut out of a second keycap.
            line.move(to: CGPoint(x: 9.4, y: 17.2))
            line.addLine(to: CGPoint(x: 5, y: 17.2))
            line.addQuadCurve(to: CGPoint(x: 1.7, y: 13.9), control: CGPoint(x: 1.7, y: 17.2))
            line.addLine(to: CGPoint(x: 1.7, y: 6.5))
            line.addQuadCurve(to: CGPoint(x: 5, y: 3.2), control: CGPoint(x: 1.7, y: 3.2))
            line.addLine(to: CGPoint(x: 17.7, y: 3.2))
            line.addQuadCurve(to: CGPoint(x: 21, y: 6.5), control: CGPoint(x: 21, y: 3.2))
            line.addLine(to: CGPoint(x: 21, y: 7.5))
            keys(7.2, at: [5.8, 9.55, 13.3, 17.05])
            keys(11.1, at: [5.8, 9.55])
            box(accent, 12, 10, 11.5, 11.5, 3.2)
            // Use a single contour for the knockout. Expanding a stroked V
            // would leave overlapping edges at the bottom when filled even-odd.
            accent.move(to: CGPoint(x: 14.5, y: 13.55))
            accent.addCurve(to: CGPoint(x: 16.1, y: 12.8), control1: CGPoint(x: 13.95, y: 12.42),
                            control2: CGPoint(x: 15.57, y: 11.67))
            accent.addLine(to: CGPoint(x: 17.75, y: 16.48))
            accent.addLine(to: CGPoint(x: 19.4, y: 12.8))
            accent.addCurve(to: CGPoint(x: 21, y: 13.55), control1: CGPoint(x: 19.93, y: 11.67),
                            control2: CGPoint(x: 21.55, y: 12.42))
            accent.addLine(to: CGPoint(x: 18.6, y: 18.78))
            accent.addQuadCurve(to: CGPoint(x: 16.9, y: 18.78), control: CGPoint(x: 17.75, y: 20.3))
            accent.closeSubpath()
        case .voice:
            box(line, 8.2, 1.9, 7.6, 12.9, 3.8)
            line.move(to: CGPoint(x: 4.5, y: 10.9))
            line.addCurve(to: CGPoint(x: 19.5, y: 10.9), control1: CGPoint(x: 4.5, y: 20.9),
                          control2: CGPoint(x: 19.5, y: 20.9))
            points(line, [(12, 18.5), (12, 21.9)])
            box(accent, 11, 5.1, 2, 4.65, 1)
        case .hideKeyboard, .showKeyboard:
            box(line, 1.8, 2.6, 20.4, 12.3, 3)
            keys(6.9, at: [5.9, 10, 14.1, 18.2])
            box(ink, 7.1, 10, 9.8, 1.85, 0.9)
            let ends: CGFloat = self == .hideKeyboard ? 18.2 : 21.5
            strokeAccent([(8, ends), (12, 39.7 - ends), (16, ends)], thickness: 2.15)
        case .pointRight, .pointLeft:
            let x: CGFloat = self == .pointRight ? 9 : 15
            width = 2.5
            points(line, [(x, 5.5), (24 - x, 12), (x, 18.5)])
        case .search:
            line.addEllipse(in: CGRect(x: 2.6, y: 2.6, width: 14.7, height: 14.7))
            points(line, [(15.3, 15.3), (21.3, 21.3)])
            accent.move(to: CGPoint(x: 9.95, y: 5.6))
            accent.addQuadCurve(to: CGPoint(x: 14.3, y: 9.95), control: CGPoint(x: 10.65, y: 9.25))
            accent.addQuadCurve(to: CGPoint(x: 9.95, y: 14.3), control: CGPoint(x: 10.65, y: 10.65))
            accent.addQuadCurve(to: CGPoint(x: 5.6, y: 9.95), control: CGPoint(x: 9.25, y: 10.65))
            accent.addQuadCurve(to: CGPoint(x: 9.95, y: 5.6), control: CGPoint(x: 9.25, y: 9.25))
            accent.closeSubpath()
        case .copy:
            box(line, 8.25, 2.25, 12.75, 14.75, 2.75)
            line.move(to: CGPoint(x: 5.1, y: 7.3))
            line.addQuadCurve(to: CGPoint(x: 3, y: 10.1), control: CGPoint(x: 3, y: 7.8))
            line.addLine(to: CGPoint(x: 3, y: 18.9))
            line.addQuadCurve(to: CGPoint(x: 5.8, y: 21.7), control: CGPoint(x: 3, y: 21.7))
            line.addLine(to: CGPoint(x: 12.8, y: 21.7))
            line.addQuadCurve(to: CGPoint(x: 15.6, y: 19.8), control: CGPoint(x: 15.1, y: 21.7))
            box(accent, 11.6, 6.5, 6, 1.85, 0.92)
        case .paste:
            box(line, 8.15, 1.9, 7.7, 4.8, 1.7)
            line.move(to: CGPoint(x: 8, y: 4.2))
            line.addLine(to: CGPoint(x: 7, y: 4.2))
            line.addQuadCurve(to: CGPoint(x: 3.8, y: 7.4), control: CGPoint(x: 3.8, y: 4.2))
            line.addLine(to: CGPoint(x: 3.8, y: 18.8))
            line.addQuadCurve(to: CGPoint(x: 7, y: 22), control: CGPoint(x: 3.8, y: 22))
            line.addLine(to: CGPoint(x: 17, y: 22))
            line.addQuadCurve(to: CGPoint(x: 20.2, y: 18.8), control: CGPoint(x: 20.2, y: 22))
            line.addLine(to: CGPoint(x: 20.2, y: 7.4))
            line.addQuadCurve(to: CGPoint(x: 17, y: 4.2), control: CGPoint(x: 20.2, y: 4.2))
            line.addLine(to: CGPoint(x: 16, y: 4.2))
            box(accent, 7.9, 11, 8.2, 1.9, 0.95)
            box(accent, 7.9, 15.3, 5.6, 1.9, 0.95)
        case .control, .left, .right, .up, .down, .tab, .enter:
            width = 1.65
            switch self {
            case .control:
                points(line, [(2.5, 15.4), (12, 5.9), (21.5, 15.4), (18.35, 18.55), (12, 12.2), (5.65, 18.55)])
            case .tab:
                points(line, [(2, 9), (11, 9), (11, 4), (19, 12), (11, 20), (11, 15), (2, 15)])
            case .enter:
                points(line, [(2, 14), (9, 7), (9, 11.5), (16, 11.5), (16, 3),
                              (21.5, 3), (21.5, 16.5), (9, 16.5), (9, 21)])
            default:
                let left: [(CGFloat, CGFloat)] = [(2, 12), (10, 4), (10, 9), (22, 9), (22, 15), (10, 15), (10, 20)]
                points(line, left.map { x, y in
                    switch self {
                    case .right: return (24 - x, y)
                    case .up: return (y, x)
                    case .down: return (y, 24 - x)
                    default: return (x, y)
                    }
                })
            }
            line.closeSubpath()
            if self == .tab { points(line, [(22, 4), (22, 20)]) }
        }
        return Art(line: line, ink: ink, accent: accent, lineWidth: width)
    }
}
#endif

#if os(iOS)
import SwiftUI

struct HandyGlyph: View {
    let mark: HandyControl
    var size: CGFloat = 24
    var accent: Color?

    init(_ mark: HandyControl, size: CGFloat = 24, accent: Color? = nil) {
        self.mark = mark
        self.size = size
        self.accent = accent
    }

    var body: some View {
        let art = mark.art
        ZStack {
            Path(art.line).stroke(style: StrokeStyle(lineWidth: art.lineWidth, lineCap: .round, lineJoin: .round))
            if !art.ink.isEmpty { Path(art.ink).fill() }
            if !art.accent.isEmpty {
                let detail = Path(art.accent).fill(style: FillStyle(eoFill: mark == .virtualKeyboard))
                if let accent { detail.foregroundStyle(accent) } else { detail }
            }
        }
        .frame(width: 24, height: 24).scaleEffect(size / 24)
        .frame(width: size, height: size)
        .allowsHitTesting(false).accessibilityHidden(true)
    }
}
#endif
