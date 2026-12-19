import OfficeDisplayCore
import SwiftUI

#if os(iOS) && !targetEnvironment(macCatalyst)
import AVFoundation
import UIKit
import VisionKit

/// The system scanner only exists in the explicitly opened sheet. Never follow a scanned URL.
@available(iOS 16, *)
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

/// iOS 15 predates the VisionKit live scanner. Use only QR metadata,
/// never saved pictures, microphone input or an automatic connection.
private struct CameraInvitationScanner: UIViewRepresentable {
    let completed: (PCInvitation?) -> Void

    final class Preview: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var camera: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }

        override func layoutSubviews() {
            super.layoutSubviews()
            guard let orientation = window?.windowScene?.interfaceOrientation,
                  let link = camera.connection, link.isVideoOrientationSupported else { return }
            switch orientation {
            case .portrait: link.videoOrientation = .portrait
            case .portraitUpsideDown: link.videoOrientation = .portraitUpsideDown
            case .landscapeLeft: link.videoOrientation = .landscapeLeft
            case .landscapeRight: link.videoOrientation = .landscapeRight
            default: break
            }
        }
    }

    // The preview binds once on the main actor, before the serial queue starts.
    // All capture mutations and metadata callbacks run on that queue. The UI
    // callback and cancellation token never leave the main actor.
    final class Reader: NSObject, AVCaptureMetadataOutputObjectsDelegate, @unchecked Sendable {
        private let session = AVCaptureSession()
        private let queue = DispatchQueue(label: "Handy.invitation.camera")
        @MainActor private var completion: ((PCInvitation?) -> Void)?
        @MainActor private var pendingStart: DispatchWorkItem?

        @MainActor func start(_ view: Preview, _ completed: @escaping (PCInvitation?) -> Void) {
            completion = completed
            view.camera.videoGravity = .resizeAspectFill
            view.camera.session = session
            let notices = NotificationCenter.default
            for name in [AVCaptureSession.runtimeErrorNotification, AVCaptureSession.wasInterruptedNotification] {
                notices.addObserver(self, selector: #selector(interrupted(_:)), name: name, object: session)
            }
            queue.async { [weak self, weak view] in
                guard let self else { return }
                guard self.configure() else { self.finish(nil); return }
                // A dismissal during configuration must not restart a retired reader.
                DispatchQueue.main.async { [weak self, weak view] in
                    guard let self, self.completion != nil, let view else { return }
                    view.setNeedsLayout()
                    let start = DispatchWorkItem { [weak self] in
                        guard let self else { return }
                        self.session.startRunning()
                        if !self.session.isRunning { self.finish(nil) }
                    }
                    self.pendingStart = start
                    self.queue.async(execute: start)
                }
            }
        }

        private func configure() -> Bool {
            dispatchPrecondition(condition: .onQueue(queue))
            guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized,
                  let camera = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: camera),
                  session.canAddInput(input) else { return false }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return false }
            session.addOutput(output)
            guard output.availableMetadataObjectTypes.contains(.qr) else { return false }
            output.setMetadataObjectsDelegate(self, queue: queue)
            output.metadataObjectTypes = [.qr]
            return true
        }

        @objc private func interrupted(_ notification: Notification) { finish(nil) }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                            from connection: AVCaptureConnection) {
            dispatchPrecondition(condition: .onQueue(queue))
            for case let qr as AVMetadataMachineReadableCodeObject in objects where qr.type == .qr {
                if let payload = qr.stringValue, let invitation = PCInvitation(uri: payload) {
                    finish(invitation)
                    break
                }
            }
        }

        private func finish(_ invitation: PCInvitation?) {
            DispatchQueue.main.async { [weak self] in
                guard let self, let completed = self.completion else { return }
                self.stop()
                completed(invitation)
            }
        }

        @MainActor func stop() {
            guard completion != nil else { return }
            completion = nil
            pendingStart?.cancel()
            pendingStart = nil
            NotificationCenter.default.removeObserver(self)
            queue.async { [self] in
                if session.isRunning { session.stopRunning() }
                for case let output as AVCaptureMetadataOutput in session.outputs {
                    output.setMetadataObjectsDelegate(nil, queue: nil)
                }
            }
        }
    }

    func makeCoordinator() -> Reader { Reader() }
    func makeUIView(context: Context) -> Preview {
        let preview = Preview()
        context.coordinator.start(preview, completed)
        return preview
    }
    func updateUIView(_ view: Preview, context: Context) {}
    static func dismantleUIView(_ view: Preview, coordinator: Reader) { coordinator.stop() }
}
#endif

extension View {
    func handyEntryField(_ palette: HandyPalette) -> some View {
        let shape = RoundedRectangle(cornerRadius: 12, style: .continuous)
        return textFieldStyle(.plain).padding(.horizontal, 14).frame(minHeight: 46)
            .background(palette.rail, in: shape)
            .overlay(shape.stroke(palette.border, lineWidth: 1))
    }
}

struct DeviceSetup: View {
    @Environment(\.colorScheme) private var scheme
    @State private var showingLink = false
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var link = ""
    @State private var address = ""
    @State private var addressError: String?
    @State private var message = ""
    @State private var candidate: PCInvitation?
    #if os(iOS) && !targetEnvironment(macCatalyst)
    @State private var scanID: UUID?
    @State private var requesting: UUID?
    #endif
    let use: (PCInvitation) -> Void
    let select: (String) -> Void
    var manualHost: ((String) -> Void)? = nil

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("取消") { dismiss() }
                    .buttonStyle(.plain).foregroundStyle(palette.accent).frame(minWidth: 44, minHeight: 44)
                Spacer()
                Text("添加电脑").font(.headline)
                Spacer()
                Color.clear.frame(width: 44, height: 1)
            }.padding(.horizontal, 16).padding(.vertical, 6)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let candidate {
                        card {
                            iconTitle("核对被控电脑", icon: "checkmark.shield")
                            Text(verbatim: candidate.host).font(.title3.monospaced()).privacySensitive()
                            Text("连接时会核对二维码中的证书。首次配对请在电脑上核对安全码并允许。")
                                .font(.callout).foregroundStyle(palette.muted)
                            Button {
                                use(candidate)
                                dismiss()
                            } label: { primary("使用此地址") }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("setup.use")
                            Button("重新选择") { self.candidate = nil }.frame(minHeight: 44)
                        }
                    } else {
                        #if os(iOS) && !targetEnvironment(macCatalyst)
                        if let id = scanID {
                            card {
                                iconTitle("对准电脑上的 Handy 二维码", icon: "qrcode.viewfinder")
                                scanner(id).id(id).frame(height: 275).clipShape(RoundedRectangle(cornerRadius: 18))
                                Button("停止扫描") { scanID = nil }.frame(minHeight: 44)
                            }
                        } else { choices }
                        #else
                        choices
                        #endif
                        if !message.isEmpty {
                            Label(message, systemImage: "exclamationmark.circle")
                                .font(.callout).foregroundStyle(palette.warning)
                        }
                    }
                }
                .frame(maxWidth: 500, alignment: .leading).padding(20)
                .frame(maxWidth: .infinity)
            }
        }
        .foregroundStyle(palette.ink).tint(palette.accent).background(palette.canvas)
        #if os(macOS)
        .frame(width: 480, height: 500)
        #elseif os(iOS) && !targetEnvironment(macCatalyst)
        .onChange(of: phase) { phase in
            if phase == .background { scanID = nil; requesting = nil; link = ""; address = ""; candidate = nil }
        }
        .onDisappear { scanID = nil; requesting = nil }
        #endif
    }

    @ViewBuilder private var choices: some View {
        addressEntry
        card {
            #if os(iOS) && !targetEnvironment(macCatalyst)
            Button { start() } label: {
                iconTitle("扫描电脑上的二维码", icon: "qrcode.viewfinder", arrow: "chevron.right")
            }
            .buttonStyle(.plain).accessibilityIdentifier("setup.scan").disabled(requesting != nil)
            Divider()
            #endif
            NearbyPicker { host in
                select(host)
                dismiss()
            }
            Divider()
            Button {
                showingLink.toggle()
                if !showingLink { link = ""; message = "" }
            } label: {
                iconTitle("使用邀请链接", icon: "link", arrow: showingLink ? "chevron.up" : "chevron.down")
            }.buttonStyle(.plain).accessibilityIdentifier("setup.invitation")
            if showingLink { manual }
        }
    }

    private func card<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 20, style: .continuous)
        return VStack(alignment: .leading, spacing: 12, content: content)
            .padding(18).frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.surface, in: shape).overlay(shape.stroke(palette.border))
    }

    private func iconTitle(_ title: String, icon: String, arrow: String? = nil) -> some View {
        HStack(spacing: 12) {
            Image(systemName: icon).font(.body.weight(.semibold)).foregroundStyle(palette.accent)
                .frame(width: 36, height: 36).background(palette.tint, in: RoundedRectangle(cornerRadius: 11))
            Text(verbatim: title).font(.body.weight(.medium))
            Spacer(minLength: 2)
            if let arrow { Image(systemName: arrow).font(.caption.weight(.medium)).foregroundStyle(palette.muted) }
        }.frame(minHeight: 44).contentShape(Rectangle())
    }

    private func primary(_ title: String, enabled: Bool = true) -> some View {
        Text(verbatim: title).font(.body.weight(.semibold)).foregroundStyle(palette.onAccent)
            .frame(maxWidth: .infinity, minHeight: 46)
            .background(palette.accent, in: RoundedRectangle(cornerRadius: 12))
            .opacity(enabled ? 1 : 0.52).contentShape(Rectangle())
    }

    @ViewBuilder private var addressEntry: some View {
        if let manualHost {
            let valid = !address.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            card {
                iconTitle("输入电脑地址", icon: "desktopcomputer")
                TextField("电脑名称或 IP 地址", text: $address)
                    .handyEntryField(palette).privacySensitive()
                    .accessibilityIdentifier("setup.address")
                    .autocorrectionDisabled()
                    #if os(iOS)
                    .textInputAutocapitalization(.never)
                    .keyboardType(.asciiCapable)
                    .submitLabel(.done)
                    #endif
                    .onSubmit { selectManual(manualHost) }
                    .onChange(of: address) { _ in addressError = nil }
                if let addressError {
                    Text(addressError).font(.footnote).foregroundStyle(palette.warning)
                        .accessibilityIdentifier("setup.addressError")
                }
                Button { selectManual(manualHost) } label: { primary("继续", enabled: valid) }
                    .buttonStyle(.plain).disabled(!valid).accessibilityIdentifier("setup.continue").measuredForLayoutCheck("addressContinue")
            }
        }
    }

    private func selectManual(_ apply: (String) -> Void) {
        switch PCDestination.parse(address) {
        case .success(let host):
            apply(host)
            dismiss()
        case .failure(let reason): addressError = reason.rawValue
        }
    }

    private var manual: some View {
        VStack(alignment: .leading, spacing: 10) {
            SecureField("粘贴 Handy 二维码中的链接", text: $link)
                .handyEntryField(palette).privacySensitive()
                .accessibilityIdentifier("setup.link")
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                .keyboardType(.asciiCapable)
                .submitLabel(.done)
                #endif
                .onSubmit(parse)
            Button(action: parse) { primary("核对链接", enabled: !link.isEmpty) }
                .buttonStyle(.plain).disabled(link.isEmpty)
            Text("可从 Windows 或 Mac 的共享窗口获取 Handy 链接。")
                .font(.callout).foregroundStyle(.secondary)
        }
    }

    private func parse() {
        #if os(iOS) && !targetEnvironment(macCatalyst)
        requesting = nil
        #endif
        guard let value = PCInvitation(uri: link) else {
            message = "添加链接无效，请使用带完整证书指纹的 Handy 二维码。"
            return
        }
        link = ""
        message = ""
        candidate = value
    }

    #if os(iOS) && !targetEnvironment(macCatalyst)
    @ViewBuilder private func scanner(_ id: UUID) -> some View {
        if #available(iOS 16, *), DataScannerViewController.isSupported {
            InvitationScanner { value in
                finishScan(value, id: id)
            } unavailable: {
                finishScan(nil, id: id)
            }
        } else {
            CameraInvitationScanner { value in finishScan(value, id: id) }
        }
    }

    private func finishScan(_ invitation: PCInvitation?, id: UUID) {
        guard scanID == id, phase != .background else { return }
        scanID = nil
        candidate = invitation
        if invitation == nil { message = "相机暂不可用，可以粘贴添加链接或手动填写地址。" }
    }

    private func start() {
        let id = UUID()
        requesting = id
        message = ""
        Task { @MainActor in
            let allowed = await AVCaptureDevice.requestAccess(for: .video)
            guard requesting == id else { return }
            requesting = nil
            guard allowed, phase != .background else {
                message = "相机不可用。可在系统设置中允许相机，或用地址连接。"
                return
            }
            if #available(iOS 16, *), DataScannerViewController.isSupported, !DataScannerViewController.isAvailable {
                message = "相机暂不可用，可以粘贴添加链接或手动填写地址。"
                return
            }
            link = ""
            scanID = id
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
    let synthetic: Bool
    @State private var addresses: [String] = []
    @State private var selection = ""
    @State private var image: CGImage?

    var body: some View {
        VStack(spacing: 12) {
            Text(synthetic ? "合成联调 · 仅测试图" : "用 iPhone 或 iPad 添加此 Mac").font(.headline)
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
                Text("选择两台设备都能访问的地址。在 iPhone 或 iPad 点「添加电脑」扫码。二维码只含地址、端口和证书指纹，双方仍需核对安全码。")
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
