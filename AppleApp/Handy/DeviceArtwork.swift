import SwiftUI
import ImageIO
import OfficeDisplayCore
#if os(macOS)
import AppKit
#else
import UIKit
#endif

@MainActor
enum LocalArtwork {
    static var kind: PCDeviceKind? {
        #if os(macOS)
        return .localMac
        #else
        #if targetEnvironment(macCatalyst) && HANDY_LINK_CHECK && HANDY_HIDDEN_VIDEO
        // Catalyst's hidden window keeps the host idiom at either test size.
        // Exercise the phone handshake too, and verify it at the loopback peer.
        let lab = ProcessInfo.processInfo.environment
        if lab["LAB_WINDOWS"] == "1", lab["LAB_CASE"] == "phone" { return .iphone }
        #endif
        switch UIDevice.current.userInterfaceIdiom {
        case .pad: return .ipad
        case .phone: return .iphone
        default: return nil
        }
        #endif
    }
}

/// Created only for a live, approved identity. Addresses and discovery
/// results never select a remembered image and do not trigger Keychain reads.
@MainActor
final class SessionDevice: ObservableObject {
    private let database: PCDeviceArtwork
    private let identity: PCDeviceArtwork.Identity
    let detected: PCDeviceKind
    @Published private(set) var custom: PCDeviceLook?
    var onChange: ((PCDeviceLook) -> Void)?
    var look: PCDeviceLook { custom ?? PCDeviceLook(detected) }

    init(identity: PCDeviceArtwork.Identity, hint: PCDeviceKind, defaults: UserDefaults) {
        let db = PCDeviceArtwork(defaults: defaults)
        self.identity = identity
        database = db
        detected = db.update(identity, kind: hint) ?? hint
        if let choice = db.choice(for: identity), permits(choice.kind) { custom = choice }
    }

    func permits(_ kind: PCDeviceKind) -> Bool {
        if case .controller = identity { return true }
        return kind.family == detected.family
    }

    func select(_ choice: PCDeviceLook?) {
        if let choice, !permits(choice.kind) { return }
        database.choose(choice, for: identity)
        custom = choice
        onChange?(look)
    }
}

private extension PCDeviceKind {
    enum Family: String, CaseIterable {
        case windows = "Windows", mac = "Mac", phone = "手机", tablet = "平板"
    }

    var family: Family {
        switch self {
        case .pc, .tower, .laptop, .aio, .convertible, .winpad, .winmini, .server: return .windows
        case .mac, .macstudio, .macpro, .mini, .imac, .imacpro, .book, .air, .pro, .neo: return .mac
        case .iphone, .android, .fold, .harmony: return .phone
        case .ipad, .droidpad, .matepad: return .tablet
        }
    }
}

@MainActor
private enum HandyArtwork {
    #if os(macOS)
    private typealias Artwork = NSImage
    #else
    private typealias Artwork = UIImage
    #endif
    private static let cache: NSCache<NSString, Artwork> = {
        let images = NSCache<NSString, Artwork>()
        images.countLimit = 60
        images.totalCostLimit = 12 * 1024 * 1024
        return images
    }()

    static func icon(_ name: String, directory: String, fallback: String, large: Bool = false) -> Image {
        let image: Artwork
        // List rows share the small decode. Only the selected computer
        // needs its full illustration, even on a long list of devices.
        let pixels = large ? 840 : 180
        let key = "\(directory)/\(name)/\(pixels)" as NSString
        if let cached = cache.object(forKey: key) {
            image = cached
        } else {
            let options = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                           kCGImageSourceThumbnailMaxPixelSize: pixels,
                           kCGImageSourceShouldCacheImmediately: true] as CFDictionary
            guard let url = Bundle.main.url(forResource: name, withExtension: "png", subdirectory: directory),
                  let source = CGImageSourceCreateWithURL(url as CFURL, nil),
                  let cg = CGImageSourceCreateThumbnailAtIndex(source, 0, options)
            else { return Image(systemName: fallback) }
            #if os(macOS)
            image = NSImage(cgImage: cg, size: .zero)
            #else
            image = UIImage(cgImage: cg)
            #endif
            cache.setObject(image, forKey: key, cost: cg.bytesPerRow * cg.height)
        }
        #if os(macOS)
        return Image(nsImage: image)
        #else
        return Image(uiImage: image)
        #endif
    }
}

struct HandyMark: View {
    @Environment(\.colorScheme) private var scheme
    let side: CGFloat

    var body: some View {
        HandyArtwork.icon(scheme == .dark ? "mark-graphite" : "mark-ivory", directory: "Brand",
                          fallback: "rectangle.on.rectangle")
            .resizable().scaledToFit().frame(width: side, height: side).accessibilityHidden(true)
    }
}

struct DeviceIllustration: View {
    let look: PCDeviceLook?
    var width: CGFloat = 48

    var body: some View {
        HandyArtwork.icon(look?.asset ?? "unknown", directory: "DeviceArt", fallback: "desktopcomputer",
                          large: width > 72)
            .resizable().scaledToFit()
            .frame(width: width, height: width * 84 / 144)
            .accessibilityHidden(true)
    }
}

struct DeviceAppearanceMenu: View {
    @ObservedObject var device: SessionDevice

    var body: some View {
        Menu {
            Button {
                device.select(nil)
            } label: {
                Label("跟随识别 · \(device.detected.title)", systemImage: device.custom == nil ? "checkmark" : "arrow.clockwise")
            }
            ForEach(PCDeviceKind.Family.allCases, id: \.self) { group in
                let choices = PCDeviceKind.allCases.filter { $0.family == group && device.permits($0) }
                if !choices.isEmpty {
                    Menu(group.rawValue) {
                        ForEach(choices, id: \.self) { value in
                            Button {
                                device.select(PCDeviceLook(value))
                            } label: {
                                if device.custom?.kind == value { Label(value.title, systemImage: "checkmark") }
                                else { Text(value.title) }
                            }
                        }
                    }
                }
            }
            if device.look.kind.finishes.count > 1 {
                Menu("机身配色") {
                    ForEach(device.look.kind.finishes, id: \.self) { finish in
                        Button {
                            device.select(PCDeviceLook(device.look.kind, finish: finish))
                        } label: {
                            if device.look.finish == finish { Label(finish.title, systemImage: "checkmark") }
                            else { Text(finish.title) }
                        }
                    }
                }
            }
            Text("仅更改本机插画，不能用来核对设备身份。")
        } label: {
            HStack(spacing: 5) {
                DeviceIllustration(look: device.look)
                Text(device.look.kind.title).lineLimit(1)
                Image(systemName: "pencil")
            }
            #if os(iOS)
            .frame(minHeight: 44)
            #endif
        }
        .accessibilityIdentifier("session.deviceAppearance")
        .accessibilityLabel("设备外观，\(device.look.kind.title)，\(device.look.finish.title)")
        .accessibilityHint("仅更改本机插画，不能用来核对设备身份。")
    }
}
