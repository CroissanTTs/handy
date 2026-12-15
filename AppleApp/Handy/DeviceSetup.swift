import OfficeDisplayCore
import SwiftUI

#if os(iOS) && !targetEnvironment(macCatalyst)
import AVFoundation
import VisionKit

/// The system scanner only exists in the explicitly opened sheet. Never follow a scanned URL.
private struct InvitationScanner: UIViewControllerRepresentable {
    let received: (PCInvitation) -> Void
    let unavailable: () -> Void

    @MainActor final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        let parent: InvitationScanner
        private var active = true
        init(_ parent: InvitationScanner) { self.parent = parent }

        func dataScanner(_ dataScanner: DataScannerViewController, didAdd added: [RecognizedItem],
                         allItems: [RecognizedItem]) {
            guard active else { return }
            for case .barcode(let code) in added {
                guard let payload = code.payloadStringValue, let invite = PCInvitation(uri: payload) else { continue }
                stop(dataScanner)
                parent.received(invite)
                return
            }
        }

        func dataScanner(_ scanner: DataScannerViewController,
                         becameUnavailableWithError error: DataScannerViewController.ScanningUnavailable) {
            guard active else { return }
            stop(scanner)
            parent.unavailable()
        }

        func start(_ scanner: DataScannerViewController) {
            guard active else { return }
            do { try scanner.startScanning() }
            catch {
                stop(scanner)
                parent.unavailable()
            }
        }

        func stop(_ scanner: DataScannerViewController) {
            active = false
            scanner.delegate = nil
            scanner.stopScanning()
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }
    func makeUIViewController(context: Context) -> DataScannerViewController {
        let scanner = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])],
                                                qualityLevel: .balanced, recognizesMultipleItems: false,
                                                isHighFrameRateTrackingEnabled: false, isHighlightingEnabled: true)
        let coordinator = context.coordinator
        scanner.delegate = coordinator
        DispatchQueue.main.async { [weak scanner] in
            if let scanner { coordinator.start(scanner) }
        }
        return scanner
    }

    func updateUIViewController(_ view: DataScannerViewController, context: Context) {}

    static func dismantleUIViewController(_ view: DataScannerViewController, coordinator: Coordinator) {
        coordinator.stop(view)
    }
}
#endif

struct DeviceSetup: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var link = ""
    @State private var message = ""
    @State private var candidate: PCInvitation?
    #if os(iOS) && !targetEnvironment(macCatalyst)
    @State private var scanning = false
    @State private var requesting: UUID?
    #endif
    let use: (PCInvitation) -> Void
    let select: (String) -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let candidate {
                        Label("核对被控电脑", systemImage: "desktopcomputer").font(.headline)
                        Text(verbatim: candidate.host).font(.title3.monospaced()).privacySensitive()
                        Text("只填入此地址。连接时将核对二维码中的证书。首次配对仍需双方确认安全码。")
                        Button("使用此地址") {
                            use(candidate)
                            dismiss()
                        }
                        .buttonStyle(.borderedProminent)
                        .accessibilityIdentifier("setup.use")
                        Button("重新选择") { self.candidate = nil }
                    } else {
                        #if os(iOS) && !targetEnvironment(macCatalyst)
                        if scanning {
                            Text("对准 Handy 接收端的加设备二维码").font(.headline)
                            InvitationScanner { value in
                                scanning = false
                                candidate = value
                            } unavailable: {
                                scanning = false
                                message = "相机暂不可用，可以粘贴添加链接或手动填写地址。"
                            }
                            .frame(height: 275).clipShape(RoundedRectangle(cornerRadius: 18))
                            Button("停止扫描") { scanning = false }
                        } else {
                            Button { start() } label: {
                                Label("扫描电脑上的二维码", systemImage: "qrcode.viewfinder")
                            }
                            .buttonStyle(.borderedProminent)
                            .accessibilityIdentifier("setup.scan")
                            .disabled(requesting != nil)
                        }
                        #endif
                        #if os(iOS) && !targetEnvironment(macCatalyst)
                        if !scanning { manual }
                        #else
                        manual
                        #endif
                        if !message.isEmpty {
                            Text(message).font(.callout).foregroundStyle(.secondary)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(20)
            }
            .navigationTitle("添加电脑")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
            }
        }
        #if os(macOS)
        .frame(minWidth: 410, minHeight: 360)
        #elseif os(iOS) && !targetEnvironment(macCatalyst)
        .onChange(of: phase) { phase in
            if phase == .background { scanning = false; requesting = nil; link = ""; candidate = nil }
        }
        .onDisappear { scanning = false; requesting = nil }
        #endif
    }

    private var manual: some View {
        VStack(alignment: .leading, spacing: 10) {
            NearbyPicker { host in
                select(host)
                dismiss()
            }
            Divider().padding(.vertical, 4)
            Text("添加链接").font(.headline)
            SecureField("粘贴 Handy 二维码中的链接", text: $link)
                .textFieldStyle(.roundedBorder).privacySensitive()
                .accessibilityIdentifier("setup.link")
                .onSubmit(parse)
            Button("核对链接", action: parse).disabled(link.isEmpty)
            Text("可从 Windows 完整版或 Mac 共享窗口添加。也可返回直接填写主机名或 IP 地址。")
                .font(.callout).foregroundStyle(.secondary)
        }
    }

    private func parse() {
        guard let value = PCInvitation(uri: link) else {
            message = "添加链接无效，请使用带完整证书指纹的 Handy 二维码。"
            return
        }
        link = ""
        message = ""
        candidate = value
    }

    #if os(iOS) && !targetEnvironment(macCatalyst)
    private func start() {
        guard DataScannerViewController.isSupported else {
            message = "本机不支持扫码，可以粘贴添加链接或手动填写地址。"
            return
        }
        let id = UUID()
        requesting = id
        message = ""
        Task { @MainActor in
            let allowed = await AVCaptureDevice.requestAccess(for: .video)
            guard requesting == id else { return }
            requesting = nil
            guard allowed, DataScannerViewController.isAvailable else {
                message = "相机不可用。可在系统设置中允许相机，或用地址连接。"
                return
            }
            link = ""
            scanning = true
        }
    }
    #endif
}

#if os(macOS)
import CoreImage
import CoreImage.CIFilterBuiltins
import Darwin

enum MacInvitationCode {
    static func image(for invitation: PCInvitation) -> CGImage? {
        let generator = CIFilter.qrCodeGenerator()
        generator.message = Data(invitation.uri.utf8)
        generator.correctionLevel = "M"
        guard let raw = generator.outputImage else { return nil }
        let paper = CIImage(color: .white).cropped(to: raw.extent.insetBy(dx: -4, dy: -4))
        let code = raw.composited(over: paper).transformed(by: .init(scaleX: 5, y: 5))
        return CIContext(options: [.useSoftwareRenderer: true]).createCGImage(code, from: code.extent)
    }

    /// Enumerate local interface addresses only for this presentation. No network request.
    static func localAddresses() -> [String] {
        var head: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&head) == 0, let head else { return [] }
        defer { freeifaddrs(head) }
        var hosts = Set<String>()
        var node: UnsafeMutablePointer<ifaddrs>? = head
        while let entry = node?.pointee {
            node = entry.ifa_next
            guard entry.ifa_flags & UInt32(IFF_UP) != 0, entry.ifa_flags & UInt32(IFF_LOOPBACK) == 0,
                  let address = entry.ifa_addr, [AF_INET, AF_INET6].contains(Int32(address.pointee.sa_family)) else { continue }
            var buffer = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(address, socklen_t(address.pointee.sa_len), &buffer, socklen_t(buffer.count),
                              nil, 0, NI_NUMERICHOST) == 0,
                  let host = PCNearby.destination(String(cString: buffer), port: Int(OfficeWire.port)) else { continue }
            hosts.insert(host)
        }
        return hosts.sorted { ($0.contains(":") ? 1 : 0, $0) < ($1.contains(":") ? 1 : 0, $1) }
    }
}

struct MacInvitationSheet: View {
    @Environment(\.dismiss) private var dismiss
    let fingerprint: String
    @State private var addresses: [String] = []
    @State private var selection = ""
    @State private var image: CGImage?

    var body: some View {
        VStack(spacing: 12) {
            Text("用 iPhone 或 iPad 添加此 Mac").font(.headline)
            if addresses.isEmpty {
                Text("没有可用的内网地址。请检查网络，或在控制端手动输入主机名。")
            } else {
                Picker("接收地址", selection: $selection) {
                    ForEach(addresses, id: \.self) { address in Text(verbatim: address).tag(address) }
                }
                if let image {
                    Image(decorative: image, scale: 1).resizable().interpolation(.none)
                        .frame(width: 242, height: 242)
                        .accessibilityLabel("Handy 添加设备二维码")
                } else { Text("无法生成二维码。请手动填写地址。") }
                Text("在同一局域网或虚拟网络中，点地址旁的扫码按钮。二维码只含地址、端口和证书指纹。双方仍需核对安全码。")
                    .font(.callout).fixedSize(horizontal: false, vertical: true)
            }
            Button("完成") { dismiss() }.keyboardShortcut(.cancelAction)
        }
        .padding(22).frame(width: 385).privacySensitive()
        .onAppear {
            addresses = MacInvitationCode.localAddresses()
            selection = addresses.first ?? ""
        }
        .onChange(of: selection) { host in
            image = PCInvitation(host: host, fingerprint: fingerprint).flatMap(MacInvitationCode.image)
        }
        .onDisappear { image = nil; addresses = []; selection = "" }
    }
}
#endif
