import OfficeDisplayCore
import SwiftUI

@main
struct HandyApp: App {
    var body: some Scene {
        #if os(macOS)
        Window("LAN Remote", id: "desktop") {
            Home().frame(minWidth: 600, minHeight: 490)
        }.defaultSize(width: 960, height: 640)
        #else
        WindowGroup { Home() }
        #endif
    }
}

struct Home: View {
    @StateObject private var remote = Remote()
    @Environment(\.scenePhase) private var phase
    @State private var forget = false

    var body: some View {
        Group {
            if remote.ready { Desktop(remote: remote) }
            else {
                NavigationStack {
                    Form {
                        Section("被控电脑") {
                            TextField("IP 地址或主机名", text: $remote.address)
                                .autocorrectionDisabled()
                                #if os(iOS)
                                .textInputAutocapitalization(.never)
                                .keyboardType(.asciiCapable)
                                #endif
                            if !remote.devices.isEmpty {
                                Menu("已配对设备") {
                                    ForEach(remote.devices, id: \.self) { host in
                                        Button(host) { remote.address = host }
                                    }
                                }
                            }
                            Picker("工作模式", selection: $remote.mode) {
                                ForEach(PCMode.allCases, id: \.self) { Text($0.rawValue) }
                            }
                        }.disabled(remote.busy)
                        Section("连接状态") {
                            HStack {
                                if remote.busy && remote.pending == nil { ProgressView().controlSize(.small) }
                                Text(remote.status)
                            }
                            if let code = remote.code {
                                Text(code).font(.title.monospacedDigit()).textSelection(.enabled)
                            }
                            if remote.busy {
                                if remote.pending != nil {
                                    Button("安全码一致，保存并连接") { remote.confirm() }
                                        .buttonStyle(.borderedProminent)
                                }
                                Button("取消", role: .cancel) { remote.disconnect() }
                            } else {
                                Button("连接") { remote.connect() }
                                    .buttonStyle(.borderedProminent).disabled(remote.address.isEmpty)
                                Button { remote.connect(files: true) } label: {
                                    Label("文件传输", systemImage: "folder")
                                }.disabled(remote.address.isEmpty)
                                if remote.devices.contains(remote.address) {
                                    Button("重新请求授权") { remote.connect(renew: true) }
                                    Button("重新授权文件传输") { remote.connect(renew: true, files: true) }
                                    Button("移除本地配对", role: .destructive) { forget = true }
                                }
                            }
                        }
                        #if os(macOS)
                        if #available(macOS 14, *) { HostPermissions() }
                        #endif
                    }
                    .formStyle(.grouped)
                    .navigationTitle("LAN Remote")
                    .confirmationDialog("请先核实对方身份。下次连接需重新配对。", isPresented: $forget) {
                        Button("移除", role: .destructive) { remote.forget() }
                    }
                }
            }
        }
        .sheet(item: $remote.fileTarget) { FileBrowser(target: $0) }
        .onChange(of: phase) { value in
            if value == .background && (remote.busy || remote.fileTarget != nil) { remote.disconnect("已进入后台，连接结束") }
        }
        .onDisappear { if remote.busy { remote.disconnect() } }
    }
}

struct Desktop: View {
    @ObservedObject var remote: Remote
    @State private var draft = ""
    @State private var expanded = true
    @State private var stats = false
    @State private var pad = false

    var body: some View {
        ZStack(alignment: .topTrailing) {
            if let frame = remote.frame {
                OfficeDisplaySurface(width: frame.image.width, height: frame.image.height,
                                     cursor: frame.visible ? (frame.x, frame.y) : nil) {
                    Image(decorative: frame.image, scale: 1).resizable()
                }
                if remote.mode == .desktop {
                    PointerSurface(remote: remote, width: frame.image.width, height: frame.image.height)
                }
            } else {
                Color.black.ignoresSafeArea()
                Text(remote.mode.rawValue).foregroundStyle(.white).frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            if remote.mode == .control || pad {
                Trackpad(remote: remote)
                    .frame(maxWidth: 320, maxHeight: 210)
                    .padding().frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
            }
            VStack(alignment: .trailing) {
                HStack {
                    if expanded {
                        if remote.mode == .desktop {
                            Button { pad.toggle() } label: { Label("触控板", systemImage: "hand.draw") }
                        }
                        Button { remote.openFiles() } label: { Label("文件传输", systemImage: "folder") }
                        Button { stats.toggle() } label: { Label("统计", systemImage: "chart.bar") }
                        Button("断开", role: .destructive) { remote.disconnect() }
                    }
                    Button { expanded.toggle() } label: {
                        Label("工具栏", systemImage: expanded ? "chevron.right" : "ellipsis")
                    }
                }.labelStyle(.iconOnly)
                if expanded && stats, let m = remote.metrics {
                    Text("首帧解码完成 \(m.firstFrameMS) ms · 已解码 \(m.frames) 帧\n编码 \(m.encodeMS) ms · 解码 \(m.decodeMS) ms\n收 \(m.received) B · 发 \(m.sent) B · 待发 \(m.pendingWrites)")
                        .font(.caption.monospacedDigit())
                }
                if expanded && remote.mode != .view {
                    if remote.mode != .text {
                        Menu("快捷键") {
                            Button("复制  Ctrl+C") { remote.chord([17, 67]) }
                            Button("粘贴  Ctrl+V") { remote.chord([17, 86]) }
                            Button("保存  Ctrl+S") { remote.chord([17, 83]) }
                            Button("切换窗口  Alt+Tab") { remote.chord([18, 9]) }
                            Button("回车") { remote.chord([13]) }
                            Button("退格") { remote.chord([8]) }
                            Button("Esc") { remote.chord([27]) }
                        }.fixedSize()
                    }
                    HStack {
                        TextField("发送至 \(remote.address)", text: $draft, axis: .vertical)
                            .textFieldStyle(.roundedBorder).lineLimit(1...3)
                        Button("发送") {
                            remote.input(.text(draft))
                            draft = ""
                        }.disabled(draft.isEmpty || draft.utf8.count > 16384)
                    }.frame(maxWidth: 310)
                }
            }
            .buttonStyle(.bordered)
            .padding(10).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14)).padding(8)
        }
    }
}

struct Trackpad: View {
    @ObservedObject var remote: Remote
    @State private var last = CGSize.zero

    var body: some View {
        VStack {
            Text("滑动移动光标").frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 1).onChanged { value in
                    remote.input(.relative(Int(value.translation.width - last.width),
                                           Int(value.translation.height - last.height)))
                    last = value.translation
                }.onEnded { _ in last = .zero })
            HStack {
                Button("左键") { click(1) }
                Button("右键") { click(3) }
                Button("上滚") { remote.input(.scroll(120, 0)) }
                Button("下滚") { remote.input(.scroll(-120, 0)) }
            }
        }.padding().background(.thinMaterial, in: RoundedRectangle(cornerRadius: 16))
    }

    private func click(_ button: Int) {
        remote.input(.button(button, true))
        remote.input(.button(button, false))
    }
}
