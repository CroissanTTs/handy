#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// Uses the same generation and key codes as the expanded shortcut panel.
extension RemoteShortcut {
    static func tablet(mac: Bool) -> [Self] {
        var keys = common(mac: mac, localPaste: true)
        keys.removeLast() // Search and Show Desktop remain in the full panel.
        keys.insert(Self("selectAll", "全选", mac ? "⌘A" : "Ctrl+A",
                         RemoteEditingKey.selectAll.codes(mac: mac)), at: 3)
        return keys
    }

    var tabletSymbol: String {
        switch id {
        case "copy": return "doc.on.doc"
        case "paste": return "doc.on.clipboard"
        case "undo": return "arrow.uturn.backward"
        case "selectAll": return "selection.pin.in.out"
        case "save": return "square.and.arrow.down"
        default: return "macwindow.on.rectangle"
        }
    }
}

/// Display only the measured primary TCP channel. No keepalive, speed
/// test or extra network timer is created to keep the symbol illuminated.
struct TabletSignalBars: View {
    let timing: PCTransportTiming?
    @State private var expired: TimeInterval?

    var body: some View {
        let deadline = timing?.primaryExpiry
        let bars = deadline == expired ? 0 : timing?.signalBars(at: ProcessInfo.processInfo.systemUptime) ?? 0
        let color = bars >= 3 ? Color(red: 0.47, green: 0.91, blue: 0.74) :
            bars == 2 ? TabletRailPage.amber : Color(red: 1, green: 0.55, blue: 0.51)
        HStack(alignment: .bottom, spacing: 2.5) {
            ForEach(0..<4, id: \.self) { index in
                RoundedRectangle(cornerRadius: 1.5)
                    .fill(index < bars ? color : .white.opacity(bars == 0 ? 0.49 : 0.24))
                    .frame(width: 3.5, height: CGFloat(5 + index * 4))
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isButton)
        .accessibilityLabel("连接状态")
        .accessibilityValue(bars == 0 ? "暂无往返数据" : "信号 \(bars) 格，共四格")
        .task(id: deadline) {
            guard let deadline else { return }
            let remaining = max(0, min(3, deadline - ProcessInfo.processInfo.systemUptime))
            do { try await Task.sleep(nanoseconds: UInt64(remaining * 1_000_000_000)) } catch { return }
            expired = deadline
        }
    }
}

struct TabletSessionPicker: View {
    @ObservedObject var workspace: ControllerWorkspace
    let close: () -> Void
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    @ScaledMetric(relativeTo: .body) private var scaledRowHeight: CGFloat = 48
    private var rowHeight: CGFloat { max(48, ceil(scaledRowHeight)) }
    private let gap: CGFloat = 6

    private func height(_ count: Int) -> CGFloat {
        CGFloat(max(1, count)) * (rowHeight + gap) - gap
    }

    private var rows: some View {
        VStack(spacing: gap) {
            ForEach(workspace.tabs) { page in
                let active = page.id == workspace.current.id
                Button {
                    close()
                    if !active { workspace.select(page.id) }
                } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "desktopcomputer")
                        Text(verbatim: workspace.name(page)).lineLimit(1).truncationMode(.middle)
                        Spacer(minLength: 4)
                        if page.grantedMode == .view {
                            Text("仅显示").font(.caption).lineLimit(1).layoutPriority(1)
                        }
                        if active { Image(systemName: "checkmark") }
                        else {
                            Text(workspace.usesLegacyDisplay(page) ? "兼容模式" : "后台").font(.caption)
                        }
                    }
                    .padding(.horizontal, 12).frame(height: rowHeight)
                    .foregroundStyle(active ? palette.accent : palette.ink)
                    .background(active ? palette.tint : palette.rail, in: RoundedRectangle(cornerRadius: 12))
                }
                .id(page.id)
                .accessibilityAddTraits(active ? .isSelected : [])
                .accessibilityIdentifier("sessions.switch")
                #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
                .measuredForLayoutCheck("pickerRow." + page.id.uuidString)
                #endif
            }
        }
    }

    // A fitting list has no scroll offset at all. In compact windows show
    // only whole rows and reveal the selection with the smallest displacement.
    @ViewBuilder private func devices(available: CGFloat) -> some View {
        let capacity = max(1, Int((available + gap + 0.5) / (rowHeight + gap)))
        if workspace.tabs.count <= capacity {
            rows
        } else {
            ScrollViewReader { reader in
                ScrollView { rows }
                    .onAppear {
                        if let index = workspace.tabs.firstIndex(where: { $0.id == workspace.current.id }),
                           index >= capacity {
                            reader.scrollTo(workspace.current.id, anchor: .bottom)
                        }
                    }
            }
            .id(capacity)
            .frame(height: height(capacity))
            .clipped()
        }
    }

    var body: some View {
        let listHeight = height(min(5, workspace.tabs.count))
        VStack(spacing: 8) {
            HStack {
                Text("切换电脑").font(.headline)
                Spacer()
                Button(action: close) {
                    Text("完成").frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .measuredForLayoutCheck("pickerDone")
            }
            GeometryReader { area in
                devices(available: area.size.height)
                    .frame(maxWidth: .infinity)
                    .measuredForLayoutCheck("pickerScroll")
            }
            .frame(minHeight: rowHeight, idealHeight: listHeight, maxHeight: listHeight)
            Button {
                close()
                workspace.showDevices()
            } label: {
                Label("连接另一台电脑", systemImage: "plus").frame(maxWidth: .infinity, minHeight: 44)
            }.accessibilityIdentifier("sessions.add")
            .measuredForLayoutCheck("pickerAdd")
        }
        .padding(16).frame(minWidth: 0, idealWidth: 318, maxWidth: 318).foregroundStyle(palette.ink)
        .background(palette.surface).tint(palette.accent)
    }
}

enum TabletRailPage: String, CaseIterable {
    case mouse, picture, resolution
    static let amber = Color(red: 1.0, green: 0.706, blue: 0.373)
    var title: String {
        switch self {
        case .mouse: return "鼠标与触控"
        case .picture: return "画面"
        case .resolution: return "分辨率"
        }
    }

    @MainActor func height(for remote: Remote) -> CGFloat {
        switch self {
        case .mouse: return 298
        case .picture:
            let choices: CGFloat = remote.canChangeDisplayStrategy && remote.displayRate.rawValue >= 1024 ? 156 : 54
            let resolution: CGFloat = remote.metrics?.reportedResolution?.reason == .local ? 68 : 44
            return 94 + choices + resolution + (remote.desktopZoom.scale > 1 ? 52 : 0)
        case .resolution: return 434
        }
    }
}

/// A compact, anchored pop-out. Its chrome stays dark on either desktop
/// appearance and the selected tool is highlighted on the adjoining rail.
struct TabletRailOptions: View {
    @ObservedObject var remote: Remote
    let page: TabletRailPage
    let generation: UUID
    let resolutionStatus: String
    let resolutionLabel: (PCDisplayResolution) -> String
    let select: (TabletRailPage?) -> Void
    @Environment(\.accessibilityReduceMotion) private var reduced
    private let accent = TabletRailPage.amber
    private let quiet = Color.white.opacity(0.68)
    private var mouse: Bool { remote.mobilePointing == .mouse }
    private var current: Bool { remote.inputGeneration == generation }
    private var canPick: Bool { remote.canChangeDisplayStrategy && remote.displayRate.rawValue >= 1024 }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                if page == .resolution {
                    Button { select(.picture) } label: {
                        Image(systemName: "chevron.left").frame(width: 44, height: 44).contentShape(Rectangle())
                    }.accessibilityLabel("返回画面")
                }
                Text(page.title).font(.headline)
                Spacer()
                Button { select(nil) } label: {
                    Image(systemName: "xmark").font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(quiet).frame(width: 44, height: 44).contentShape(Rectangle())
                }.accessibilityLabel("关闭面板").accessibilityIdentifier("desktop.dismissPanel")
            }
            .padding(.leading, page == .resolution ? 6 : 20).padding(.trailing, 5).frame(height: 54)
            Rectangle().fill(.white.opacity(0.12)).frame(height: 1)
            ScrollView(showsIndicators: false) {
                VStack(alignment: .leading, spacing: 10) {
                    switch page {
                    case .mouse: mouseOptions
                    case .picture: pictureOptions
                    case .resolution: resolutionOptions
                    }
                }
                .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            }
            .id(page)
        }
        .font(.subheadline.weight(.medium)).foregroundStyle(.white)
        .tint(accent).buttonStyle(.plain)
        .background(Color(red: 0.11, green: 0.115, blue: 0.126).opacity(0.985),
                    in: RoundedRectangle(cornerRadius: 20, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(.white.opacity(0.16)).allowsHitTesting(false))
        .shadow(color: .black.opacity(0.28), radius: 14, y: 6)
        .contentShape(Rectangle())
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("desktop.panel." + page.rawValue)
    }

    private func chip(_ text: String, icon: String, pointSize: CGFloat = 15, selected: Bool,
                      action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: icon).font(.system(size: pointSize, weight: .medium))
                Text(text).lineLimit(1).minimumScaleFactor(0.78)
            }
            .frame(maxWidth: .infinity, minHeight: 46)
            .foregroundStyle(selected ? Color(red: 0.18, green: 0.1, blue: 0.035) : Color.white)
            .background(selected ? accent : .white.opacity(0.09), in: RoundedRectangle(cornerRadius: 11))
            .animation(HandyMotion.selection(reduced), value: selected)
            .contentShape(Rectangle())
        }
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var mouseOptions: some View {
        Group {
            HStack(spacing: 8) {
                ForEach(MobilePointing.allCases, id: \.self) { mode in
                    chip(mode.title, icon: mode == .mouse ? "cursorarrow" : "hand.tap",
                         selected: mode == remote.mobilePointing) {
                        remote.setPointing(mode, generation: generation)
                    }.accessibilityIdentifier("desktop.mode." + mode.rawValue)
                }
            }
            let on = mouse ? remote.mouseHover : remote.touchShowsMouse
            let name = mouse ? "悬停" : "显示鼠标"
            Button {
                if mouse { remote.setMouseHover(!on, generation: generation) }
                else { remote.setTouchShowsMouse(!on, generation: generation) }
            } label: {
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(name)
                        Text(mouse ? "移动时同步电脑光标" : "在触控位置显示光标")
                            .font(.caption).foregroundStyle(quiet)
                    }
                    Spacer()
                    Capsule().fill(on ? accent : Color.white.opacity(0.23))
                        .frame(width: 44, height: 26)
                        .overlay {
                            Circle().fill(Color.white).frame(width: 22, height: 22).offset(x: on ? 9 : -9)
                        }
                        .animation(HandyMotion.selection(reduced), value: on)
                }
                .frame(minHeight: 58).contentShape(Rectangle())
            }
            .accessibilityIdentifier(mouse ? "desktop.mouseHover" : "desktop.showPointer")
            .accessibilityLabel(name).accessibilityValue(on ? "开" : "关")
            Rectangle().fill(.white.opacity(0.12)).frame(height: 1)
            Text("光标大小").font(.caption.weight(.medium)).foregroundStyle(quiet)
            HStack(spacing: 6) {
                ForEach(PCMobilePointerSize.allCases, id: \.self) { size in
                    chip(size.shortTitle, icon: "cursorarrow",
                         pointSize: CGFloat(12 + size.rawValue * 3), selected: size == remote.pointerSize) {
                        guard current, remote.canInput else { return }
                        remote.pointerSize = size
                    }
                    .accessibilityLabel(size.title)
                    .accessibilityIdentifier("desktop.pointerSize." + String(size.rawValue))
                }
            }.measuredForLayoutCheck("pointerSizes")
        }
    }

    private func row(_ title: String, icon: String, note: String? = nil, checked: Bool? = nil,
                     perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            HStack(spacing: 10) {
                Image(systemName: icon).frame(width: 23)
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: title)
                    if let note { Text(verbatim: note).font(.caption).foregroundStyle(quiet) }
                }
                Spacer(minLength: 2)
                if checked == nil { Image(systemName: "chevron.right").foregroundStyle(quiet) }
                else if checked == true { Image(systemName: "checkmark").font(.body.bold()) }
            }
            .padding(.horizontal, 12).frame(minHeight: note == nil ? 44 : 56)
            .foregroundStyle(checked == true ? accent : .white)
            .background(checked == true ? accent.opacity(0.13) : .white.opacity(0.07),
                        in: RoundedRectangle(cornerRadius: 11))
            .animation(HandyMotion.selection(reduced), value: checked)
            .contentShape(Rectangle())
        }
        .accessibilityAddTraits(checked == true ? .isSelected : [])
    }

    @ViewBuilder private var pictureOptions: some View {
        if canPick {
            ForEach(PCStrategy.ordered, id: \.self) { value in
                row(value.title, icon: value == .office ? "doc.text" : value == .auto ? "slider.horizontal.3" : "play.rectangle",
                    checked: value == remote.strategy) {
                    remote.changeDisplayStrategy(value, generation: generation)
                }.accessibilityIdentifier("desktop.strategy." + value.rawValue)
            }
        } else {
            Text(remote.metrics?.videoFallback == true ? "视频已回退，重新连接后可再试" :
                 remote.displayRate.rawValue < 1024 ? "当前使用办公优先" : "在连接前设置画面策略")
                .foregroundStyle(quiet).frame(minHeight: 44)
        }
        if let frame = remote.frame {
            HStack(spacing: 8) {
                VStack(alignment: .leading, spacing: 3) {
                    Text("接收画面").font(.caption).foregroundStyle(quiet)
                    Text(verbatim: "\(frame.image.width) × \(frame.image.height)").font(.footnote.monospacedDigit())
                }
                Spacer(minLength: 0)
                if remote.canChangeDisplayResolution {
                    Button { select(.resolution) } label: {
                        HStack(spacing: 4) {
                            Text("调整分辨率").font(.subheadline.weight(.medium))
                            Image(systemName: "chevron.right").font(.caption)
                        }.foregroundStyle(accent).frame(minHeight: 44).contentShape(Rectangle())
                    }
                    .accessibilityIdentifier("desktop.resolution").measuredForLayoutCheck("railResolution")
                }
            }.frame(minHeight: 44)
            if remote.metrics?.reportedResolution?.reason == .local {
                Text("电脑已在本地调整分辨率").font(.caption).foregroundStyle(quiet)
            }
        }
        if remote.desktopZoom.scale > 1 {
            row("还原画面", icon: "arrow.down.right.and.arrow.up.left") {
                remote.zoomFromTouch(DesktopZoom(), generation: generation)
            }
        }
    }

    @ViewBuilder private var resolutionOptions: some View {
        if remote.canChangeDisplayResolution {
            ForEach(PCDisplayResolution.allCases, id: \.self) { value in
                row(resolutionLabel(value), icon: "display",
                    checked: (remote.metrics?.requestedResolution ?? .original) == value) {
                    remote.changeDisplayResolution(value, generation: generation)
                }.accessibilityIdentifier("desktop.resolution." + String(value.pixels?.width ?? 0))
            }
            Text(verbatim: remote.resolutionScope).font(.caption).foregroundStyle(quiet).fixedSize(horizontal: false, vertical: true)
        }
        Text(resolutionStatus).font(.footnote).foregroundStyle(accent).measuredForLayoutCheck("railResult")
    }
}

/// These are sampled traffic, accepted frames and TCP RTT. No host, address
/// or credentials need to be visible on the remote desktop.
struct TabletSignalDetails<Diagnostics: View>: View {
    @ObservedObject var remote: Remote
    let size: CGSize
    let anchor: CGRect
    let close: () -> Void
    @ViewBuilder let diagnostics: () -> Diagnostics
    @State var revealing = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var contentHeight: CGFloat = 0
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    private var rtt: String {
        guard remote.ready, !remote.isParked,
              let value = remote.metrics?.transport.livePrimaryMS(at: ProcessInfo.processInfo.systemUptime) else { return "—" }
        return value < 1 ? "<1 ms" : String(format: "%.0f ms", value)
    }

    private func metric(_ title: String, _ value: String, icon: String) -> some View {
        HStack {
            Label(title, systemImage: icon).foregroundStyle(palette.muted)
            Spacer()
            Text(verbatim: value).monospacedDigit()
        }
        .frame(minHeight: 32)
    }

    var body: some View {
        let width = min(revealing ? 536 : 340, size.width - 106)
        let estimate: CGFloat = revealing ? 310 : 142
        let height = min(size.height - 24, 58 + (contentHeight > 0 ? contentHeight : estimate))
        let x = min(size.width - 94 - width, max(12, anchor.minX))
        let proposed = anchor.midY < size.height / 2 ? anchor.maxY + 8 : anchor.minY - 8 - height
        let y = min(size.height - 12 - height, max(12, proposed))
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Text("连接状态").font(.headline)
                Button {
                    withAnimation(HandyMotion.panel(reduceMotion)) { contentHeight = 0; revealing.toggle() }
                } label: {
                    HStack(spacing: 4) {
                        Text(revealing ? "收起诊断" : "详细诊断")
                        Image(systemName: revealing ? "chevron.up" : "chevron.down").font(.caption.bold())
                    }
                    .font(.subheadline.weight(.medium)).frame(minHeight: 44).contentShape(Rectangle())
                }
                .foregroundStyle(palette.accent).accessibilityIdentifier("desktop.toggleDiagnostics")
                .measuredForLayoutCheck("signalToggle")
                Spacer(minLength: 2)
                Button(action: close) {
                    Image(systemName: "xmark").font(.body.weight(.medium))
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }.accessibilityLabel("关闭连接状态")
            }
            .padding(.leading, 18).padding(.trailing, 6).frame(height: 56)
            .measuredForLayoutCheck("signalHeader")
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 6) {
                    if remote.offersMicrophone {
                        RemoteMicrophoneControl(remote: remote)
                        Divider()
                    }
                    metric("TCP 往返", rtt, icon: "arrow.left.arrow.right")
                    metric("下载", remote.activeRateLabels?.download ?? "—", icon: "arrow.down")
                    metric("接收帧率", remote.activeRateLabels?.pictureRate ?? "—", icon: "rectangle.stack")
                    if revealing {
                        Divider().padding(.vertical, 8)
                        diagnostics().frame(maxWidth: .infinity, alignment: .leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .measuredForLayoutCheck("signalDiagnostics")
                            .transition(HandyMotion.slide(reduceMotion, y: -8))
                    }
                }
                .padding(.horizontal, 18).padding(.vertical, 12)
                .background(GeometryReader { proxy in
                    Color.clear
                        .onAppear { contentHeight = ceil(proxy.size.height) }
                        .onChange(of: proxy.size.height) { contentHeight = ceil($0) }
                })
            }
        }
        .buttonStyle(.plain).foregroundStyle(palette.ink)
        .frame(width: width, height: height)
        .background(palette.surface, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(palette.border).allowsHitTesting(false))
        .shadow(color: .black.opacity(0.22), radius: 16, y: 5)
        .contentShape(Rectangle())
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isModal)
        .accessibilityIdentifier("desktop.signalSummary")
        .measuredForLayoutCheck("signalSummary")
        .position(x: x + width / 2, y: y + height / 2)
    }
}

struct TabletSessionLabel<Icon: View>: View {
    let title: String
    let width: CGFloat
    @ViewBuilder let icon: () -> Icon

    var body: some View {
        HStack(spacing: 5) {
            icon().accessibilityHidden(true)
            Text(verbatim: title)
        }
        .font(.subheadline.weight(.medium)).lineLimit(1).minimumScaleFactor(0.72)
        .frame(width: width, height: 44).contentShape(Rectangle())
    }
}

/// Only the help, shortcut keys and dock consume taps. The transparent pad
/// routes gestures through the desktop's existing TouchCanvas underneath.
struct TabletPortraitDeck<Stats: View>: View {
    let plan: PCMobilePortrait
    let generation: UUID
    @ObservedObject var remote: Remote
    let palette: HandyPalette
    let batch: () -> Void
    @ViewBuilder let stats: () -> Stats
    @State private var gestureHelp = false

    private var inset: CGFloat { plan.pad.width < 800 ? 24 : 32 }

    var body: some View {
        ZStack(alignment: .topLeading) {
            palette.canvas
                .frame(width: plan.dock.width, height: plan.dock.maxY - plan.media.maxY)
                .position(x: plan.dock.midX, y: (plan.media.maxY + plan.dock.maxY) / 2)
                .allowsHitTesting(false)
            HStack(spacing: 10) { stats() }
                .font(.subheadline.monospacedDigit()).foregroundStyle(palette.muted)
                .lineLimit(1).minimumScaleFactor(0.72)
                .padding(.horizontal, inset)
                .frame(width: plan.details.width, height: plan.details.height)
                .background(palette.rail)
                .position(x: plan.details.midX, y: plan.details.midY)
                .allowsHitTesting(false)
            pad.frame(width: plan.pad.width, height: plan.pad.height)
                .measuredForLayoutCheck("portraitPad")
                .position(x: plan.pad.midX, y: plan.pad.midY)
            shortcuts.frame(width: plan.keys.width, height: plan.keys.height)
                .position(x: plan.keys.midX, y: plan.keys.midY)
            dock.frame(width: plan.dock.width, height: plan.dock.height)
                .overlay(alignment: .top) { Divider() }
                .position(x: plan.dock.midX, y: plan.dock.midY)
        }
        .foregroundStyle(palette.ink)
        .buttonStyle(.plain)
    }

    private var pad: some View {
        VStack(spacing: 0) {
            if plan.pad.height >= 184 {
                HStack {
                    Text("全屏触控").font(.headline)
                    Spacer()
                    Button { gestureHelp = true } label: {
                        Label("手势", systemImage: "questionmark.circle")
                            .font(.subheadline).frame(minWidth: 72, minHeight: 44)
                            .contentShape(Rectangle())
                    }
                    .foregroundStyle(palette.muted)
                    .measuredForLayoutCheck("tabletGestures")
                    .popover(isPresented: $gestureHelp) {
                        VStack(alignment: .leading, spacing: 14) {
                            Text("触控手势").font(.headline)
                            Text("单指移动指针，轻点左击，按稳再拖动。")
                            Text("双指轻点右击，双指滑动滚动页面。")
                            Text("捏合调整本机显示比例。")
                            Button("完成") { gestureHelp = false }.frame(minHeight: 44)
                        }
                        .padding(20).frame(maxWidth: 356)
                    }
                }
                .frame(height: 54)
            }
            VStack(spacing: 6) {
                if plan.pad.height >= 166 {
                    Circle().fill(palette.accent).frame(width: 10, height: 10)
                        .padding(11).background(palette.tint, in: Circle())
                        .overlay(Circle().strokeBorder(palette.accent.opacity(0.45)))
                        .accessibilityHidden(true)
                }
                Text("滑动移动指针").font(.subheadline.weight(.semibold))
                Text("轻点左击，双指轻点右击，双指滑动滚屏")
                    .font(.subheadline).foregroundStyle(palette.muted)
            }
            .lineLimit(1).minimumScaleFactor(0.75)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background {
                TabletDots(color: palette.muted.opacity(0.25))
                    .background(palette.deviceBackground)
                    .clipShape(RoundedRectangle(cornerRadius: 15))
            }
            .overlay(RoundedRectangle(cornerRadius: 15).strokeBorder(palette.border))
            .allowsHitTesting(false)
            .padding(.vertical, 6)
        }
        .padding(.horizontal, inset)
    }

    private var shortcuts: some View {
        let mac = remote.features?.macOS == true
        let keys = RemoteShortcut.tablet(mac: mac)
        let send = remote.routedInput
        return VStack(spacing: 8) {
            if plan.keys.height >= 174 {
                HStack {
                    Text("常用操作").font(.headline)
                    Spacer()
                    Button { remote.beginShortcuts(generation: generation) } label: {
                        Label("全部", systemImage: "command")
                            .font(.subheadline).frame(minWidth: 72, minHeight: 44)
                            .contentShape(Rectangle())
                    }
                    .foregroundStyle(palette.muted)
                    .measuredForLayoutCheck("tabletAll")
                }
            }
            ForEach(0..<plan.rows, id: \.self) { row in
                HStack(spacing: 8) {
                    ForEach(keys.dropFirst(row * 3).prefix(3)) { item in
                        Button {
                            guard generation == remote.inputGeneration, remote.mobilePointing == .mouse,
                                  remote.features?.macOS == mac, remote.canInput,
                                  remote.actionToken == nil, remote.fileTarget == nil else { return }
                            if item.id == "paste" { remote.pasteLocal(generation: generation) }
                            else { PCKeys.chord(item.keys).forEach(send) }
                        } label: {
                            HStack(spacing: 14) {
                                Image(systemName: item.tabletSymbol).frame(width: 24).accessibilityHidden(true)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(verbatim: item.title).font(.subheadline.weight(.medium))
                                    Text(verbatim: item.hint).font(.caption.monospaced()).foregroundStyle(palette.muted)
                                }
                            }
                            .lineLimit(1).minimumScaleFactor(0.76)
                            .padding(.horizontal, 16)
                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                            .background(palette.deviceBackground, in: RoundedRectangle(cornerRadius: 9))
                            .contentShape(Rectangle())
                        }
                        .accessibilityIdentifier("desktop.portrait." + item.id)
                        .accessibilityLabel(Text(verbatim: item.title + " " + item.hint))
                        .measuredForLayoutCheck("portrait." + item.id)
                    }
                }
            }
        }
        .padding(.horizontal, inset).padding(.vertical, 6)
    }

    private var dock: some View {
        HStack(spacing: 0) {
            Button { remote.beginDirectTyping(generation: generation) } label: {
                dockItem("键盘", "keyboard")
            }
            .accessibilityIdentifier("desktop.quickInput")
            .measuredForLayoutCheck("quickInput")
            Button(action: batch) { dockItem("批量输出", "square.and.pencil") }
                .accessibilityIdentifier("desktop.batch")
                .measuredForLayoutCheck("tabletBatch")
            Button { remote.beginActions(at: .voice, generation: generation) } label: {
                dockItem("语音", "mic")
            }
            .accessibilityIdentifier("desktop.voice")
            .measuredForLayoutCheck("tabletVoice")
        }
    }

    private func dockItem(_ title: String, _ symbol: String) -> some View {
        Label(title, systemImage: symbol).font(.callout.weight(.medium))
            .frame(maxWidth: .infinity, minHeight: 48).contentShape(Rectangle())
    }
}
#endif
