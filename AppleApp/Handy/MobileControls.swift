import SwiftUI
import OfficeDisplayCore

private struct DetailsHeight: PreferenceKey {
    static let defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// The controller panel and floating pad share the same bounds so landscape,
/// split view and keyboard resizes cannot put controls on top of one another.
struct MobileControls<Stats: View, Sender: View>: View {
    @ObservedObject var remote: Remote
    @Binding var stretch: Bool
    let statistics: Stats
    let textSender: Sender
    var focusDraft: (UUID) -> Void = { _ in }
    @State var expanded = true
    @State var showStatistics = false
    @State var showPad = false
    @State var detailsHeight: CGFloat? = nil
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    private var canSend: Bool {
        remote.canInput && remote.actionToken == nil && remote.fileTarget == nil
    }

    var body: some View {
        #if os(iOS)
        if remote.usingFullPad {
            fullPad
        } else if remote.typingDirectly {
            DirectTypingPanel(remote: remote, generation: remote.inputGeneration)
                .id(remote.inputGeneration)
        } else { normal }
        #else
        normal
        #endif
    }

    @ViewBuilder private var normal: some View {
        if remote.adjustingZoom {
            zoomPanel
        } else {
            controls
        }
    }

    private var controls: some View {
        GeometryReader { proxy in
            let layout = PCMobileLayout(size: proxy.size, expanded: expanded,
                                        pad: canSend && (remote.mode == .control || (remote.mode == .desktop && showPad)))
            #if os(iOS)
            if let box = layout.inputButton, canSend && !remote.isTemporary {
                inputMenu(size: box.size, generation: remote.inputGeneration)
                    .measuredForLayoutCheck("quickInput")
                    .position(x: box.midX, y: box.midY)
            }
            #endif
            if let pad = layout.pad {
                Trackpad(remote: remote)
                    .id(remote.inputGeneration)
                    .frame(width: pad.width, height: pad.height)
                    .measuredForLayoutCheck("pad")
                    .position(x: pad.midX, y: pad.midY)
            }
            VStack(alignment: .trailing, spacing: 4) {
                toolbar(width: layout.panel.width, hasPad: layout.pad != nil)
                    .measuredForLayoutCheck("toolbar")
                if expanded {
                    fittedDetails
                        .padding(.horizontal, 8)
                        .padding(.bottom, 8)
                }
            }
            .frame(width: layout.panel.width, alignment: .trailing)
            .measuredForLayoutCheck("panel")
            .handyPanel(16)
            .frame(width: layout.panel.width, height: layout.panel.height, alignment: .topTrailing)
            .position(x: layout.panel.midX, y: layout.panel.midY)
        }
        .coordinateSpace(name: "mobileRoot")
    }

    @ViewBuilder private var fittedDetails: some View {
        if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
            ViewThatFits(in: .vertical) {
                details.fixedSize(horizontal: false, vertical: true)
                ScrollView { details }
            }
        } else {
            // Keep menu space scrollable over a keyboard, without blocking the
            // entire right side of a tall iPad when only one row is visible.
            ScrollView {
                details.fixedSize(horizontal: false, vertical: true)
                    .background {
                        GeometryReader { area in
                            Color.clear.preference(key: DetailsHeight.self, value: area.size.height)
                        }
                    }
            }
            .frame(maxHeight: detailsHeight)
            .onPreferenceChange(DetailsHeight.self) { height in
                detailsHeight = height > 0 ? ceil(height) : nil
            }
        }
    }

    private func toolbar(width: CGFloat, hasPad: Bool) -> some View {
        // Keep every action 44 pt, including at the split-view breakpoint.
        // Count the actual buttons, never reserve space for unavailable actions.
        let tools = 3 + (canSend && !remote.isTemporary ? 1 : 0)
            + (canSend && remote.mode == .desktop ? 1 : 0) + (remote.canOpenFiles ? 1 : 0)
        let room = width - 44 * CGFloat(tools)
        return HStack(spacing: 0) {
            if expanded {
                if canSend && remote.mode == .desktop && room >= 30 {
                    let mode = hasPad ? "直接触摸和浮动触控板" : "直接触摸"
                    let short = hasPad ? "触摸\n触控板" : "直接\n触摸"
                    Text(verbatim: room >= 68 ? (hasPad ? "触摸＋触控板" : mode) : short)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(palette.accent)
                        .lineLimit(2).minimumScaleFactor(0.7).multilineTextAlignment(.center)
                        .padding(.horizontal, 2)
                        .frame(width: min(room, 88), height: 44)
                        .accessibilityLabel(Text(verbatim: mode))
                        .accessibilityIdentifier("desktop.pointingMode")
                        .measuredForLayoutCheck("pointingMode")
                }
                if canSend && !remote.isTemporary {
                    tool(remote.canExchangeClipboard ? "组合、语音与剪贴板" : "组合与语音", icon: "waveform") { _ = remote.beginActions() }
                        .accessibilityIdentifier("desktop.actions")
                        .measuredForLayoutCheck("actions")
                }
                if canSend && remote.mode == .desktop {
                    tool("触控板", icon: showPad ? "hand.draw.fill" : "hand.draw") { showPad.toggle() }
                }
                if remote.canOpenFiles {
                    tool("文件传输", icon: "folder") { remote.openFiles() }
                }
                tool("统计", icon: showStatistics ? "chart.bar.fill" : "chart.bar") { showStatistics.toggle() }
                Button(role: .destructive) { remote.disconnect() } label: {
                    Label("断开", systemImage: "xmark.circle").labelStyle(.iconOnly)
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityLabel("断开")
            }
            Button { expanded.toggle() } label: {
                Group {
                    if expanded {
                        Image(systemName: "chevron.right")
                    } else {
                        Text("工具").font(.caption.weight(.semibold)).foregroundStyle(palette.accent)
                            .lineLimit(1).minimumScaleFactor(0.65)
                    }
                }
                .frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityIdentifier("工具栏")
            .accessibilityLabel(expanded ? "工具栏" : "工具")
            .accessibilityHint(expanded ? "收起工具栏，保留桌面" : "展开工具栏")
        }
        .buttonStyle(.plain)
        .font(.body)
        .frame(height: 46)
    }

    private func tool(_ title: String, icon: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon)
                .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(Text(verbatim: title))
    }

    private var details: some View {
        VStack(alignment: .trailing, spacing: 8) {
            if remote.needsResume {
                Button(remote.isTemporary ? "确认是测试图，启用操作" : "已重连，继续控制") { remote.resumeInput() }
                    .buttonStyle(.borderedProminent)
            } else if remote.waitingForDisplay {
                Label("等待新画面", systemImage: "clock").font(.caption)
                    .accessibilityIdentifier("desktop.waitingForDisplay")
            } else if remote.mode.displays && !remote.canInput {
                Label("仅查看", systemImage: "eye").font(.caption)
            }
            if remote.mode.displays || (canSend && remote.mode == .control) {
                HStack {
                    if remote.mode.displays {
                        fitButton
                        if remote.frame != nil && !remote.needsResume {
                            let generation = remote.inputGeneration
                            tool(remote.desktopZoom.scale > 1 ? "调整缩放" : "放大画面",
                                 icon: remote.desktopZoom.scale > 1 ? "magnifyingglass.circle.fill" : "plus.magnifyingglass") {
                                remote.beginZoom(generation: generation)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("desktop.zoom")
                            .accessibilityHint("暂停远端操作，在本机缩放和移动画面")
                            .measuredForLayoutCheck("zoom")
                        }
                    }
                    #if os(iOS)
                    if canSend && (remote.mode == .desktop || remote.mode == .control) {
                        let generation = remote.inputGeneration
                        tool("全屏触控板", icon: "hand.tap") {
                            remote.beginFullPad(generation: generation)
                        }
                        .accessibilityIdentifier("desktop.fullPad")
                        .accessibilityHint("在整个窗口滑动光标，轻点左键，双指轻点右键")
                        .buttonStyle(.plain)
                        .measuredForLayoutCheck("fullPadStart")
                    }
                    #endif
                    if canSend && !remote.isTemporary && remote.mode != .text {
                        #if os(iOS)
                        HardwareKeyboardButton(command: remote.features?.macOS == true ? .system : .control,
                                               send: remote.routedInput)
                            .id(remote.inputGeneration)
                            .frame(width: 44, height: 44)
                            .handyHelp("点按转发实体键盘，再次点按或按 ⌘. 退出。中文请用文字框")
                        #endif
                        Menu("快捷键") { RemoteShortcutItems(remote: remote) }.fixedSize()
                    }
                }
            }
            if canSend {
                if remote.isTemporary {
                    HStack {
                        Button("测试按键") { remote.chord([65]) }
                        Button("测试文字") { remote.input(.text("Handy test")) }
                    }
                } else { textSender.measuredForLayoutCheck("sender") }
            }
            if showStatistics { statistics }
        }
        .buttonStyle(.bordered)
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    #if os(iOS)
    @State private var legacyInput: UUID?
    @Environment(\.sizeCategory) private var textSize

    private func inputMenu(size: CGSize, generation: UUID) -> some View {
        Group {
            if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                Menu {
                    inputItems(generation: generation)
                } label: {
                    inputLabel(size)
                }
                .menuOrder(.fixed)
            } else {
                // iOS 15 has no fixed menu ordering. Preserve the order and
                // keep the original authorization interval while the sheet is up.
                Button { legacyInput = generation } label: { inputLabel(size) }
                    .buttonStyle(.plain)
                    .confirmationDialog("输入", isPresented: Binding(
                        get: { legacyInput != nil },
                        set: { if !$0 { legacyInput = nil } }
                    ), titleVisibility: .hidden, presenting: legacyInput) { active in
                        inputItems(generation: active)
                        Button("取消", role: .cancel) {}
                    }
            }
        }
        .accessibilityLabel("输入")
        .accessibilityHint("虚拟键盘、批量输出或语音输入")
        .accessibilityIdentifier("desktop.quickInput")
        .onChange(of: generation) { _ in legacyInput = nil }
        .onDisappear { legacyInput = nil }
    }

    private func inputLabel(_ size: CGSize) -> some View {
        Group {
            if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                ViewThatFits(in: .horizontal) {
                    Label("输入", systemImage: "keyboard").fixedSize()
                    Image(systemName: "keyboard")
                }
            } else if size.width >= 92 && textSize <= .large {
                Label("输入", systemImage: "keyboard").lineLimit(1)
            } else {
                Image(systemName: "keyboard")
            }
        }
        .font(.callout.weight(.medium))
        .foregroundStyle(palette.onAccent)
        .padding(.horizontal, 8)
        .frame(width: size.width, height: size.height)
        .background(palette.accent, in: Capsule())
        .contentShape(Rectangle())
    }

    @ViewBuilder private func inputItems(generation: UUID) -> some View {
        Button { remote.beginDirectTyping(generation: generation) } label: {
            Label("虚拟键盘", systemImage: "keyboard")
        }
        Button {
            guard let key = remote.prepareBatch(generation: generation) else { return }
            showStatistics = false
            focusDraft(key)
            expanded = true
        } label: {
            Label("批量输出", systemImage: "doc.text")
        }
        Button { remote.beginActions(at: .voice, generation: generation) } label: {
            Label("语音输入", systemImage: "mic")
        }
    }

    private var fullPad: some View {
        let generation = remote.inputGeneration
        let surface: PCTouchGesture.Surface
        if remote.mode == .desktop, let frame = remote.frame {
            surface = .desktop(width: frame.image.width, height: frame.image.height, stretch: stretch)
        } else { surface = .trackpad }
        return ZStack(alignment: .topTrailing) {
            MobileTouchSurface(surface: surface, zoom: remote.desktopZoom,
                               relativeTouches: true, send: remote.routedPadInput)
                .id(generation)
                .accessibilityLabel("全屏触控板，轻点左键，双指轻点右键，按住后滑动拖拽，双指滑动滚动")
            FullPadControls { remote.endFullPad(generation: generation) }
                .id(generation)
                .padding(6)
        }
    }
    #endif

    private var zoomPanel: some View {
        let generation = remote.inputGeneration
        let zoom = remote.desktopZoom
        return VStack(spacing: 2) {
            HStack(spacing: 4) {
                Text("本机查看 · 单指平移，双指缩放")
                    .font(.caption).foregroundStyle(.secondary)
                if remote.frame?.visible == true {
                    tool("定位光标", icon: "scope") { remote.locateCursor(generation: generation) }
                        .accessibilityIdentifier("desktop.zoomCursor")
                        .measuredForLayoutCheck("zoomCursor")
                }
            }
            HStack(spacing: 2) {
                tool("缩小", icon: "minus.magnifyingglass") {
                    remote.updateZoom(DesktopZoom(scale: zoom.scale - 0.5, center: zoom.center),
                                      generation: generation)
                }
                .disabled(zoom.scale <= 1)
                Text(verbatim: "\(Int((zoom.scale * 100).rounded()))%")
                    .font(.callout.monospacedDigit()).frame(minWidth: 48)
                    .accessibilityIdentifier("desktop.zoomValue")
                tool("放大", icon: "plus.magnifyingglass") {
                    remote.updateZoom(DesktopZoom(scale: zoom.scale + 0.5, center: zoom.center),
                                      generation: generation)
                }
                .disabled(zoom.scale >= 4)
                Button {
                    remote.endZoom(reset: true, generation: generation)
                } label: {
                    Text("还原").frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityIdentifier("desktop.zoomReset")
                Button {
                    remote.endZoom(reset: false, generation: generation)
                } label: {
                    Text("完成").frame(minHeight: 32)
                }
                .buttonStyle(.borderedProminent)
                .accessibilityIdentifier("desktop.zoomDone")
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 8).padding(.top, 8).padding(.bottom, 4)
        .handyPanel(16)
        .measuredForLayoutCheck("zoomPanel")
        .padding(6)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
    }

    private var fitButton: some View {
        Button {
            // Stop the old gesture before switching both the image and the touch map.
            remote.releaseInputs()
            stretch.toggle()
        } label: {
            let title = stretch ? "恢复等比" : "铺满窗口"
            let icon = stretch ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right"
            if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                ViewThatFits(in: .horizontal) {
                    Label(title, systemImage: icon).fixedSize()
                    Image(systemName: icon).accessibilityLabel(title)
                }
            } else {
                Image(systemName: icon).accessibilityLabel(Text(verbatim: title))
            }
        }
        .accessibilityIdentifier("desktop.fit")
        .accessibilityHint("仅在当前窗口拉伸画面，受控电脑分辨率不变")
    }
}

#if os(iOS)
private struct FullPadControls: View {
    let finish: () -> Void
    @State private var hints = true

    var body: some View {
        VStack(alignment: .trailing, spacing: 0) {
            HStack(spacing: 4) {
                Button { hints.toggle() } label: {
                    Image(systemName: hints ? "hand.tap.fill" : "hand.tap")
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .accessibilityLabel(hints ? "收起手势提示" : "显示手势提示")
                Button(action: finish) {
                    Text("退出全屏触控板").font(.callout).frame(minHeight: 44)
                }
                .accessibilityIdentifier("desktop.fullPadDone")
                .measuredForLayoutCheck("fullPadEnd")
            }
            if hints {
                Text("轻点左键 · 双指轻点右键\n长按后滑动拖拽 · 双指滚动")
                    .font(.caption).foregroundStyle(.secondary)
                    .multilineTextAlignment(.trailing)
                    .padding(.bottom, 8)
            }
        }
        .padding(.horizontal, 10)
        .handyPanel(14)
    }
}
#endif

struct RemoteShortcutItems: View {
    @ObservedObject var remote: Remote

    var body: some View {
        let mac = remote.features?.macOS == true
        let modifier = mac ? 91 : 17
        let key = mac ? "⌘" : "Ctrl+"
        Group {
            Button("远端复制  \(key)C") { remote.chord([modifier, 67]) }
            Button("远端粘贴  \(key)V") { remote.chord([modifier, 86]) }
            Button("保存  \(key)S") { remote.chord([modifier, 83]) }
            Button(mac ? "切换应用  ⌘Tab" : "切换窗口  Alt+Tab") { remote.chord([mac ? 91 : 18, 9]) }
            if !mac { Button("文件资源管理器  Win+E") { remote.chord([91, 69]) } }
            Button("回车") { remote.chord([13]) }
            Button("退格") { remote.chord([8]) }
            Button("Esc") { remote.chord([27]) }
            Section("方向键") {
                ForEach([37, 38, 39, 40], id: \.self) { code in
                    Button(["←", "↑", "→", "↓"][code - 37]) { remote.chord([code]) }
                }
            }
        }
    }
}

#if HANDY_ENTRY_CHECK && os(macOS)
struct MobileWidgetFrames: PreferenceKey {
    static let defaultValue: [String: CGRect] = [:]
    static func reduce(value: inout [String: CGRect], nextValue: () -> [String: CGRect]) {
        value.merge(nextValue(), uniquingKeysWith: { _, new in new })
    }
}
#endif

extension View {
    @ViewBuilder func measuredForLayoutCheck(_ id: String) -> some View {
        #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
        background(MobileLayoutMarker(name: id))
        #elseif HANDY_ENTRY_CHECK && os(macOS)
        background {
            GeometryReader { proxy in
                Color.clear.preference(key: MobileWidgetFrames.self, value: [id: proxy.frame(in: .named("mobileRoot"))])
            }
        }
        #else
        self
        #endif
    }
}
