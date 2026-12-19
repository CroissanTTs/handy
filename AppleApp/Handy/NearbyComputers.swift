import Foundation
import OfficeDisplayCore
import SwiftUI

/// One short foreground search. Never opens a desktop socket, reads a key or accepts an invitation.
@MainActor
final class NearbyComputerList: NSObject, ObservableObject, @preconcurrency NetServiceBrowserDelegate,
                                @preconcurrency NetServiceDelegate {
    @Published private(set) var searching = false
    @Published private(set) var addresses: [String] = []
    @Published private(set) var message = ""
    private var browser: NetServiceBrowser?
    private var queued: [NetService] = []
    private var resolving: NetService?
    private var remaining = 12
    private var timeout: Task<Void, Never>?
    #if os(macOS)
    private var broadcast: WindowsDiscovery?
    #endif

    func start() {
        guard !searching else { return }
        addresses.removeAll()
        message = ""
        searching = true
        remaining = 12
        let browser = NetServiceBrowser()
        self.browser = browser
        // NetService delegates are delivered on their scheduling run loop.
        browser.schedule(in: .main, forMode: .common)
        browser.delegate = self
        browser.searchForServices(ofType: PCNearby.service, inDomain: PCNearby.domain)
        #if os(macOS)
        broadcast = WindowsDiscovery { [weak self] address in self?.offer(address) }
        #endif
        timeout = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: 6_000_000_000) } catch { return }
            self?.stop()
        }
    }

    func stop() {
        guard searching else { return }
        searching = false
        timeout?.cancel()
        timeout = nil
        browser?.delegate = nil
        browser?.stop()
        browser?.remove(from: .main, forMode: .common)
        browser = nil
        resolving?.delegate = nil
        resolving?.stop()
        resolving?.remove(from: .main, forMode: .common)
        resolving = nil
        queued.removeAll()
        #if os(macOS)
        broadcast?.stop()
        broadcast = nil
        #endif
        if addresses.isEmpty && message.isEmpty {
            #if os(iOS) && !targetEnvironment(macCatalyst)
            message = "未发现电脑。连接 Windows 时，请扫描 Handy 首页二维码，或填写 Windows 的 IP 地址。"
            #else
            message = "未发现电脑。可扫码添加，或直接填入固定地址。"
            #endif
        }
    }

    private func offer(_ address: String) {
        guard searching, addresses.count < 16, !addresses.contains(address) else { return }
        message = ""
        addresses.append(address)
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didNotSearch errorDict: [String: NSNumber]) {
        guard self.browser === browser, searching else { return }
        message = "本地查找不可用，请检查局域网权限或使用地址。"
    }

    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) {
        guard self.browser === browser, searching, remaining > 0,
              service.domain.lowercased() == PCNearby.domain,
              service.type.lowercased() == PCNearby.service else { return }
        remaining -= 1
        queued.append(service)
        resolveNext()
    }

    private func resolveNext() {
        guard searching, resolving == nil, !queued.isEmpty else { return }
        let service = queued.removeFirst()
        resolving = service
        service.schedule(in: .main, forMode: .common)
        service.delegate = self
        service.resolve(withTimeout: 1.5)
    }

    private func finish(_ service: NetService) {
        service.delegate = nil
        service.stop()
        service.remove(from: .main, forMode: .common)
        resolving = nil
        resolveNext()
    }

    func netService(_ sender: NetService, didNotResolve errorDict: [String: NSNumber]) {
        if resolving === sender { finish(sender) }
    }

    func netServiceDidResolveAddress(_ sender: NetService) {
        guard resolving === sender else { return }
        defer { finish(sender) }
        guard searching, sender.port == Int(OfficeWire.port) else { return }
        for data in (sender.addresses ?? []).prefix(8) {
            if let host = PCNearby.resolved(data, servicePort: sender.port) { offer(host) }
        }
    }
}

struct NearbyPicker: View {
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }
    @StateObject private var computers = NearbyComputerList()
    @Environment(\.scenePhase) private var phase
    let use: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            Button {
                if computers.searching { computers.stop() } else { computers.start() }
            } label: {
                HStack(spacing: 12) {
                    Image(systemName: "network").font(.body.weight(.semibold)).foregroundStyle(palette.accent)
                        .frame(width: 36, height: 36).background(palette.tint, in: RoundedRectangle(cornerRadius: 11))
                    Text(computers.searching ? "停止查找" : "查找附近电脑").font(.body.weight(.medium))
                    Spacer(minLength: 2)
                    Image(systemName: computers.searching ? "stop.fill" : "chevron.right")
                        .font(.caption.weight(.medium)).foregroundStyle(palette.muted)
                }.frame(minHeight: 44).contentShape(Rectangle())
            }
            .buttonStyle(.plain).accessibilityIdentifier("setup.nearby")
            if computers.searching {
                HStack { ProgressView().controlSize(.small); Text("正在本地网络中查找 Handy…") }
            }
            ForEach(computers.addresses, id: \.self) { address in
                Button {
                    computers.stop()
                    use(address)
                } label: {
                    Label(address, systemImage: "desktopcomputer").frame(minHeight: 44)
                }
                .privacySensitive()
            }
            if !computers.addresses.isEmpty {
                Text("点地址即可填入，连接前请核实电脑身份。").font(.caption).foregroundStyle(.secondary)
            }
            if !computers.message.isEmpty {
                Text(computers.message).font(.callout).foregroundStyle(.secondary)
            }
        }
        .onDisappear { computers.stop() }
        .onChange(of: phase) { if $0 == .background { computers.stop() } }
    }
}

#if os(macOS)
import Darwin
import Network

/// Exactly one request on the LAN. No address enumeration or desktop connection.
/// The socket is nonblocking and closes at the end of the foreground search.
@MainActor
private final class WindowsDiscovery {
    private let source: DispatchSourceRead
    private let query = PCNearby.Query()
    private var remaining = 128

    init?(offer: @escaping (String) -> Void) {
        let socket = Darwin.socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP)
        guard socket >= 0 else { return nil }
        var enable: Int32 = 1
        guard setsockopt(socket, SOL_SOCKET, SO_BROADCAST, &enable, socklen_t(MemoryLayout.size(ofValue: enable))) == 0,
              fcntl(socket, F_SETFL, O_NONBLOCK) == 0 else {
            Darwin.close(socket)
            return nil
        }
        var target = sockaddr_in()
        target.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        target.sin_family = sa_family_t(AF_INET)
        target.sin_addr.s_addr = INADDR_BROADCAST
        target.sin_port = PCNearby.Query.port.bigEndian
        let packet = query.packet
        let sent = withUnsafePointer(to: &target) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { peer in
                packet.withUnsafeBytes {
                    sendto(socket, $0.baseAddress, $0.count, 0, peer, socklen_t(MemoryLayout<sockaddr_in>.size))
                }
            }
        }
        guard sent == packet.count else { Darwin.close(socket); return nil }
        source = DispatchSource.makeReadSource(fileDescriptor: socket, queue: .main)
        source.setCancelHandler { Darwin.close(socket) }
        source.setEventHandler { [weak self] in
            guard let self, !self.source.isCancelled else { return }
            var peer = sockaddr_in()
            var length = socklen_t(MemoryLayout<sockaddr_in>.size)
            var payload = [UInt8](repeating: 0, count: 64)
            let received = withUnsafeMutablePointer(to: &peer) { address in
                address.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    recvfrom(socket, &payload, 64, 0, $0, &length)
                }
            }
            self.remaining -= 1
            if received < 0 || self.remaining == 0 { self.stop() }
            guard received > 0, length == MemoryLayout<sockaddr_in>.size,
                  peer.sin_family == sa_family_t(AF_INET),
                  self.query.matches(Data(payload.prefix(received)), port: UInt16(bigEndian: peer.sin_port)),
                  let ip = withUnsafeBytes(of: peer.sin_addr, { IPv4Address(Data($0)) }),
                  let host = PCNearby.destination(ip.debugDescription, port: Int(OfficeWire.port)) else { return }
            offer(host)
        }
        source.resume()
    }

    func stop() { source.cancel() }
    deinit { source.cancel() }
}

@MainActor
final class NearbyAnnouncement: NSObject, @preconcurrency NetServiceDelegate, ObservableObject {
    @Published private(set) var active = false
    @Published private(set) var message = ""
    private var service: NetService?

    func start() {
        guard !active else { return }
        let name = "Handy-" + UUID().uuidString.prefix(8)
        let service = NetService(domain: PCNearby.domain, type: PCNearby.service, name: name,
                                 port: Int32(OfficeWire.port))
        self.service = service
        service.schedule(in: .main, forMode: .common)
        service.delegate = self
        active = true
        message = "正在发布临时名称…"
        service.publish()
    }

    func netServiceDidPublish(_ sender: NetService) {
        if service === sender { message = "同一局域网的 Handy 可以发现此 Mac，仍需手动批准连接。" }
    }

    func netService(_ sender: NetService, didNotPublish errorDict: [String: NSNumber]) {
        guard service === sender else { return }
        stop()
        message = "无法发布本地服务。请核对局域网权限，或改用二维码和地址。"
    }

    func stop() {
        service?.delegate = nil
        service?.stop()
        service?.remove(from: .main, forMode: .common)
        service = nil
        message = ""
        active = false
    }

    deinit { service?.stop() }
}
#endif
