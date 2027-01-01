import SwiftUI
import OfficeDisplayCore
#if os(iOS)
import UIKit

/// The current desktop's own window only. Other scenes may show a different computer.
@MainActor
private final class DesktopRotation: ObservableObject {
    weak var anchor: UIView?

    func rotate(unavailable: @escaping @MainActor () -> Void) {
        #if !targetEnvironment(macCatalyst)
        if #available(iOS 16, *), !HandyLayout.exerciseIOS15,
           let scene = anchor?.window?.windowScene, scene.activationState == .foregroundActive {
            let landscape: Bool
            if #available(iOS 26, *) {
                landscape = scene.effectiveGeometry.interfaceOrientation.isLandscape
            } else {
                landscape = scene.interfaceOrientation.isLandscape
            }
            scene.requestGeometryUpdate(.iOS(interfaceOrientations: landscape ? .portrait : .landscape)) { _ in
                Task { @MainActor in unavailable() }
            }
            return
        }
        #endif
        unavailable()
    }
}

private struct DesktopRotationAnchor: UIViewRepresentable {
    let target: DesktopRotation
    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        view.isUserInteractionEnabled = false
        target.anchor = view
        return view
    }
    func updateUIView(_ view: UIView, context: Context) { target.anchor = view }
}
#endif

#if os(iOS)
/// Compatibility tools have dynamic heights. Reserve their actual footprint
/// in the same coordinates as the UIKit desktop, including in view-only mode.
struct CompatibilityPanelBounds: PreferenceKey {
    static let defaultValue: CGRect? = nil
    static func reduce(value: inout CGRect?, nextValue: () -> CGRect?) {
        if let rect = nextValue() { value = rect }
    }
}

private struct PanelTouchRegion: View {
    var body: some View {
        GeometryReader { proxy in
            Color.clear.preference(key: CompatibilityPanelBounds.self,
                                   value: proxy.frame(in: .named("desktopTools")))
        }
        .allowsHitTesting(false)
    }
}
#endif

private struct DetailsHeight: PreferenceKey {
    static let defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// The controller panel and floating pad share the same bounds so landscape,
/// split view and keyboard resizes cannot put controls on top of one another.
struct MobileControls<Stats: View, Sender: View>: View {
    @Environment(\.handySessions) private var workspace
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @ObservedObject var remote: Remote
    @Binding var stretch: Bool
    // Most frames and pointer updates never need the detail or draft view.
    // Build each only while its own presentation is open.
    let statistics: () -> Stats
    let textSender: () -> Sender
    var focusDraft: (UUID) -> Void = { _ in }
    var editingDraft = false
    @Binding var expanded: Bool
    @Binding var showStatistics: Bool
    @Binding var showPad: Bool
    @Binding var showDraft: Bool
    @Binding var placement: PCFloatingPlacement
    @Binding var physicalVisible: Bool
    var portrait: PCMobilePortrait? = nil
    var tabletBar = false
    var floating = false
    @State private var tabletStatistics = false
    @State var detailsHeight: CGFloat? = nil
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    private var canSend: Bool {
        remote.canInput && remote.actionToken == nil && remote.fileTarget == nil
    }

    private var quickEnabled: Bool {
        #if os(iOS)
        canSend && !remote.isTemporary && (!expanded || !editingDraft)
        #else
        false
        #endif
    }

    private var compactDesktop: Bool {
        #if os(iOS)
        remote.mode == .desktop && !showStatistics && !showDraft && textSize <= .extraLarge
        #else
        false
        #endif
    }

    private var hasCursorMenu: Bool {
        #if os(iOS)
        remote.mode.displays && remote.frame != nil && !remote.isTemporary
        #else
        false
        #endif
    }

    private var showRates: Bool {
        #if os(iOS)
        remote.mode.displays && !remote.isTemporary && textSize <= .extraLarge
        #else
        false
        #endif
    }

    var body: some View {
        #if os(iOS)
        if remote.usingFullPad {
            fullPad
        } else if remote.showingShortcuts {
            MobileShortcutPanel(remote: remote, generation: remote.inputGeneration)
                .id(remote.inputGeneration)
        } else if remote.typingDirectly {
            DirectTypingPanel(remote: remote, generation: remote.inputGeneration,
                              controlKeys: remote.mode == .desktop ?
                                  keyPreferences[keyDestination].controlEditingKeys(mac: keyDestination == .mac) : [:])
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

    private func visibleDesktop(in size: CGSize) -> CGRect? {
        guard remote.mode.displays, let image = remote.frame?.image else { return nil }
        return DesktopViewport(desktopWidth: image.width, desktopHeight: image.height,
                               in: CGRect(origin: .zero, size: size),
                               stretch: stretch, zoom: remote.desktopZoom)?.visibleRect
    }

    private var controls: some View {
        GeometryReader { proxy in
            #if os(iOS)
            if floating {
                sessionRail(in: proxy.size)
            } else if usingDesktopBar && tabletBar {
                tabletTools(in: proxy.size)
            } else if usingDesktopBar, let bar = PCMobileToolbar(size: proxy.size, desktop: visibleDesktop(in: proxy.size),
                                                          clipboard: remote.canExchangeClipboard) {
                desktopTools(bar, size: proxy.size)
            } else { floatingTools(in: proxy) }
            #else
            floatingTools(in: proxy)
            #endif
        }
        #if os(iOS)
        .background { DesktopRotationAnchor(target: rotation).frame(width: 0, height: 0) }
        .sheet(item: $editingLayout) { destination in
            PhysicalKeyEditor(destination: destination, draft: keyPreferences[destination]) { layout in
                keyPreferences[destination] = layout
            }
        }
        .alert("旋转画面", isPresented: $rotationHint) {
            Button("知道了", role: .cancel) {}
        } message: {
            Text("关闭系统的方向锁定，转动设备即可切换横竖屏。使用多窗口时，请先将 Handy 切到全屏。")
        }
        #endif
        .coordinateSpace(name: "mobileRoot")
        .tint(palette.accent)
        .onChange(of: editingDraft) { active in if active { showDraft = true } }
    }

    @ViewBuilder private func floatingTools(in proxy: GeometryProxy) -> some View {
        let layout = PCMobileLayout(size: proxy.size, expanded: expanded,
                                    pad: canSend && (remote.mode == .control || (remote.mode == .desktop && showPad)),
                                    reserveExpandedInput: quickEnabled, compactDesktop: compactDesktop,
                                    showRates: showRates, visibleDesktop: visibleDesktop(in: proxy.size))
        #if os(iOS)
        if let box = layout.inputButton, quickEnabled {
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
            toolbar(width: layout.panel.width, hasPad: layout.pad != nil, singleRow: layout.singleRow,
                    status: layout.status)
                .measuredForLayoutCheck("toolbar")
            if expanded && !layout.singleRow {
                fittedDetails(inlineInput: quickEnabled && layout.inputButton == nil, foldDraft: layout.foldDraft)
                    .padding(.horizontal, 8)
                    .padding(.bottom, 8)
            }
        }
        .frame(width: layout.panel.width, alignment: .trailing)
        .measuredForLayoutCheck("panel")
        .handyPanel(16)
        #if os(iOS)
        .background(PanelTouchRegion())
        #endif
        .frame(width: layout.panel.width, height: layout.panel.height, alignment: .topTrailing)
        .position(x: layout.panel.midX, y: layout.panel.midY)
    }

    @ViewBuilder private func fittedDetails(inlineInput: Bool, foldDraft: Bool) -> some View {
        if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
            ViewThatFits(in: .vertical) {
                details(inlineInput: inlineInput, foldDraft: foldDraft).fixedSize(horizontal: false, vertical: true)
                ScrollView { details(inlineInput: inlineInput, foldDraft: foldDraft) }
            }
        } else {
            // Keep menu space scrollable over a keyboard, without blocking the
            // entire right side of a tall iPad when only one row is visible.
            ScrollView {
                details(inlineInput: inlineInput, foldDraft: foldDraft).fixedSize(horizontal: false, vertical: true)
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

    private var permitsFloatingPad: Bool {
        #if os(iOS)
        !quickKeyboard
        #else
        true
        #endif
    }

    private func toolbar(width: CGFloat, hasPad: Bool, singleRow: Bool, status: PCMobileLayout.Status) -> some View {
        // Keep every action 44 pt, including at the split-view breakpoint.
        // Count the actual buttons, never reserve space for unavailable actions.
        let tools = 3 + (canSend && !remote.isTemporary ? 1 : 0)
            + (permitsFloatingPad && canSend && remote.mode == .desktop ? 1 : 0) + (hasCursorMenu || remote.canOpenFiles ? 1 : 0)
        let spare = width - 44 * CGFloat(tools - 1) - status.rawValue - (singleRow ? 252 : 0)
        // On narrow phones the pad already has an entry under More. Keep
        // the live mouse switch and every remaining hit area at least 44 pt.
        let foldPad = permitsFloatingPad && canSend && remote.mode == .desktop && hasCursorMenu && spare < 44
        let room = spare + (foldPad ? 44 : 0)
        return HStack(spacing: 0) {
            if expanded {
                #if os(iOS)
                if canSend && remote.mode == .desktop && room >= 44 {
                    mouseSwitch(width: min(88, room), icon: false, generation: remote.inputGeneration)
                }
                #else
                if canSend && remote.mode == .desktop && room >= 30 {
                    let mode = hasPad ? "直接触摸和浮动触控板" : "直接触摸"
                    let short = hasPad ? "触摸\n触控板" : "直接\n触摸"
                    Text(verbatim: room >= 64 ? (hasPad ? "触摸＋触控板" : mode) : short)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(palette.accent)
                        .lineLimit(2).minimumScaleFactor(0.7).multilineTextAlignment(.center)
                        .padding(.horizontal, 2)
                        .frame(width: min(room, 88), height: 44)
                        .accessibilityLabel(Text(verbatim: mode))
                        .accessibilityIdentifier("desktop.pointingMode")
                        .measuredForLayoutCheck("pointingMode")
                }
                #endif
                if singleRow { secondaryTools(singleRow: true) }
                if canSend && !remote.isTemporary {
                    tool(remote.canExchangeClipboard ? "组合、语音与剪贴板" : "组合与语音", icon: "waveform") { _ = remote.beginActions() }
                        .accessibilityIdentifier("desktop.actions")
                        .measuredForLayoutCheck("actions")
                }
                if permitsFloatingPad && canSend && remote.mode == .desktop && !foldPad {
                    tool("触控板", icon: showPad ? "hand.draw.fill" : "hand.draw") { showPad.toggle() }
                }
                #if os(iOS)
                if hasCursorMenu {
                    moreMenu(generation: remote.inputGeneration)
                        .measuredForLayoutCheck("more")
                } else if remote.canOpenFiles {
                    tool("文件传输", icon: "folder") { remote.openFiles() }
                }
                #else
                if remote.canOpenFiles {
                    tool("文件传输", icon: "folder") { remote.openFiles() }
                }
                #endif
                statisticsButton(status)
                Button(role: .destructive) { remote.disconnect() } label: {
                    Label("断开", systemImage: "xmark.circle").labelStyle(.iconOnly)
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityLabel("断开")
                .foregroundStyle(palette.warning)
                .measuredForLayoutCheck("disconnect")
            }
            Button {
                if expanded { showDraft = false }
                expanded.toggle()
            } label: {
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
            .measuredForLayoutCheck("collapse")
        }
        .buttonStyle(.plain)
        .font(.body)
        .frame(height: 46)
    }

    private func statisticsButton(_ status: PCMobileLayout.Status) -> some View {
        let rates = remote.activeRateLabels
        let icon = showStatistics ? "chart.bar.fill" : "chart.bar"
        return Button {
            if tabletBar { tabletStatistics.toggle() }
            else { showStatistics.toggle() }
        } label: {
            HStack(spacing: status == .traffic ? 2 : 4) {
                Image(systemName: icon).font(status == .traffic ? .caption2 : .body)
                if status != .icon {
                    if status == .traffic, let stacked = rates?.stackedTraffic {
                        Text(verbatim: stacked)
                            .font(.caption2.monospacedDigit()).multilineTextAlignment(.leading)
                            .lineLimit(2).minimumScaleFactor(0.74)
                            .measuredForLayoutCheck("statusTraffic")
                    } else if let traffic = rates?.compactTraffic, let accepted = rates?.accepted {
                        VStack(spacing: 1) {
                            Text(verbatim: traffic)
                            Text(verbatim: accepted).foregroundStyle(.primary)
                        }
                        .font(.caption2.monospacedDigit())
                        .lineLimit(1).minimumScaleFactor(0.74)
                        .measuredForLayoutCheck("statusSample")
                    } else {
                        Text(rates == nil ? "连接统计" : "采样中…").font(.caption).lineLimit(1)
                    }
                }
            }
            .frame(width: status.rawValue, height: 44).contentShape(Rectangle())
        }
        .accessibilityLabel("统计")
        .accessibilityValue(Text(verbatim: rates?.spoken ?? ""))
        .accessibilityHint(showStatistics ? "收起统计详情" : "展开统计详情")
        .measuredForLayoutCheck("statusButton")
    }

    private func tool(_ title: String, icon: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: icon)
                .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
        }
        .accessibilityLabel(Text(verbatim: title))
    }

    private func secondaryTools(singleRow: Bool) -> some View {
        HStack(spacing: singleRow ? 0 : 8) {
            if remote.mode.displays {
                fitButton(iconOnly: singleRow)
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
            if permitsFloatingPad && canSend && (remote.mode == .desktop || remote.mode == .control) {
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
                if physicalVisible {
                    hardwareButton
                        .id(remote.inputGeneration)
                        .frame(width: 56, height: 44)
                        .handyHelp("点按转发实体键盘，再次点按或按 ⌘. 退出。中文请用文字框")
                }
                let generation = remote.inputGeneration
                Button {
                    remote.beginShortcuts(generation: generation)
                } label: {
                    Text("快捷键").font(.callout.weight(.medium))
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .frame(width: singleRow ? 64 : 52, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityHint("常用操作、按键与组合")
                .measuredForLayoutCheck("shortcuts")
                #else
                Menu("快捷键") { RemoteShortcutItems(remote: remote) }.fixedSize()
                #endif
            }
        }
    }

    private func details(inlineInput: Bool, foldDraft: Bool) -> some View {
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
                secondaryTools(singleRow: false)
            }
            if canSend && !foldDraft {
                if remote.isTemporary {
                    HStack {
                        Button("测试按键") { remote.chord([65]) }
                        Button("测试文字") { remote.input(.text("Handy test")) }
                    }
                } else {
                    HStack(spacing: 4) {
                        textSender().measuredForLayoutCheck("sender")
                        #if os(iOS)
                        if inlineInput {
                            inputMenu(size: CGSize(width: 48, height: 48), generation: remote.inputGeneration)
                                .measuredForLayoutCheck("quickInput")
                        }
                        #endif
                    }
                }
            }
            if showStatistics { statistics().measuredForLayoutCheck("compatibilityStatistics") }
        }
        .buttonStyle(.bordered)
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    #if os(iOS)
    @State private var legacyInput: UUID?
    @State private var editingLayout: PhysicalKeyEditor.Destination?
    var keyPreferences = PhysicalKeyPreferences()

    private var keyDestination: PhysicalKeyEditor.Destination {
        remote.features?.macOS == true ? .mac : .windows
    }

    private var hardwareButton: some View {
        HardwareKeyboardButton(layout: keyPreferences[keyDestination], send: remote.routedInput,
                               paste: remote.mode == .desktop ? remote.routedPaste : nil, mac: keyDestination == .mac,
                               shareWindows: { [weak remote] in remote?.needsWindowsClipboardWrite == true })
    }

    @State private var rotationHint = false
    @StateObject private var rotation = DesktopRotation()
    @Environment(\.sizeCategory) private var textSize

    private var usingDesktopBar: Bool {
        remote.mode == .desktop && canSend && !remote.isTemporary && !showPad && !showDraft &&
            !showStatistics && !editingDraft && textSize <= .extraLarge
    }

    private func railLabel<Icon: View>(_ title: String, height: CGFloat = 56, @ViewBuilder icon: () -> Icon) -> some View {
        VStack(spacing: 3) {
            icon().accessibilityHidden(true)
            Text(title).font(.system(size: 11, weight: .medium)).lineLimit(1)
        }
        .frame(width: 58, height: height).contentShape(Rectangle())
    }

    private func toggleRail() {
        remote.releaseTouchesKeepingBar()
        withAnimation(HandyMotion.panel(reduceMotion)) {
            toolPanel = nil
            expanded.toggle()
        }
    }

    #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
    @Environment(\.motionFixture) private var motionFixture
    @Environment(\.accessibilityReduceMotion) private var systemReduceMotion
    private var reduceMotion: Bool { motionFixture?.reduced ?? systemReduceMotion }
    #else
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    #endif
    @State private var groupStart: PCFloatingPlacement?
    @State private var handleStart: PCFloatingPlacement?
    @GestureState private var moving = false

    private func reposition(in size: CGSize, group: Bool) -> some Gesture {
        // Use the start of this drag rather than a changing view origin.
        DragGesture(minimumDistance: 5, coordinateSpace: .global)
            .updating($moving) { _, state, _ in state = true }
            .onChanged { value in
                if group {
                    let origin = groupStart ?? placement
                    groupStart = origin
                    placement = origin.movingGroup(by: value.translation, in: size)
                } else {
                    let origin = handleStart ?? placement
                    handleStart = origin
                    placement = origin.movingHandle(by: value.translation, in: size)
                }
            }
    }

    private func settleGroup(in size: CGSize) {
        guard groupStart != nil else { return }
        groupStart = nil
        withAnimation(reduceMotion ? nil : .easeOut(duration: 0.18)) {
            placement = placement.snapped(in: size)
        }
    }

    @State private var switchingComputer = false
    var railSelection: Binding<TabletRailPage?> = .constant(nil)
    var signalPanel: Binding<Bool> = .constant(false)
    private func showSignal() {
        remote.releaseTouchesKeepingBar()
        withAnimation(HandyMotion.modal(reduceMotion)) {
            toolPanel = nil
            signalPanel.wrappedValue = true
        }
    }
    private func hideSignal() {
        withAnimation(HandyMotion.modal(reduceMotion)) { signalPanel.wrappedValue = false }
    }

    private func showTool(_ page: TabletRailPage?) {
        withAnimation(HandyMotion.panel(reduceMotion)) { toolPanel = page }
    }

    private var toolPanel: TabletRailPage? {
        get { railSelection.wrappedValue }
        nonmutating set { railSelection.wrappedValue = newValue }
    }
    #if HANDY_ENTRY_CHECK
    @Environment(\.railSample) private var railSample
    #endif

    /// A pan wins before a tap anywhere inside either half. Using a Menu
    /// here would let UIKit consume the initial touch before the drag starts.
    private func floatingAction(in size: CGSize, tap: @escaping () -> Void) -> some Gesture {
        reposition(in: size, group: true)
            .onEnded { _ in settleGroup(in: size) }
            .exclusively(before: TapGesture().onEnded { tap() })
    }

    private func adjustGroup(_ direction: AccessibilityAdjustmentDirection, in size: CGSize) {
        placement = placement.movingGroup(by: CGSize(width: 0, height: direction == .increment ? size.height : -size.height),
                                          in: size)
    }

    private func connectionGroup(in size: CGSize) -> some View {
        let rect = placement.groupRect(in: size)
        let timing = remote.isParked || !remote.ready ? nil : remote.metrics?.transport
        return HStack(spacing: 0) {
            TabletSignalBars(timing: timing)
                .frame(width: workspace == nil ? rect.width : PCMobileStage.signal.width, height: rect.height)
                .contentShape(Rectangle())
                .gesture(floatingAction(in: size, tap: showSignal))
                .accessibilityIdentifier("desktop.signal")
                .accessibilityHint("点按查看，拖动可移动整个工具组")
                .accessibilityAction { showSignal() }
                .accessibilityAdjustableAction { adjustGroup($0, in: size) }
                .measuredForLayoutCheck("statusButton")
            if let workspace {
                HStack(spacing: 4) {
                    Image(systemName: "rectangle.on.rectangle")
                    Text("\(max(1, workspace.tabs.count))").font(.caption.weight(.semibold))
                }
                .frame(width: PCMobileStage.sessions.width, height: rect.height).contentShape(Rectangle())
                .gesture(floatingAction(in: size) { switchingComputer.toggle() })
                .accessibilityElement(children: .ignore).accessibilityAddTraits(.isButton)
                .accessibilityLabel("切换电脑或添加连接")
                .accessibilityIdentifier("desktop.sessions")
                .accessibilityHint("点按切换，拖动可移动整个工具组")
                .accessibilityAction { switchingComputer.toggle() }
                .accessibilityAdjustableAction { adjustGroup($0, in: size) }
                .measuredForLayoutCheck("sessionSwitcher")
                .popover(isPresented: $switchingComputer) {
                    TabletSessionPicker(workspace: workspace) { switchingComputer = false }
                }
            }
        }
        .foregroundStyle(.white).tint(.white)
        .frame(width: rect.width, height: rect.height)
        .shadow(color: .black.opacity(0.90), radius: 1.5, y: 1)
        .background(Color(white: 0.06).opacity(reduceTransparency ? 0.96 : 0.36), in: Capsule())
        .overlay(Capsule().stroke(.white.opacity(0.26), lineWidth: 0.75).allowsHitTesting(false))
        .measuredForLayoutCheck("connectionGroup")
        .position(x: rect.midX, y: rect.midY)
    }

    private func railButton(_ label: String, _ icon: HandyControl, height: CGFloat, active: Bool = false,
                            perform: @escaping () -> Void) -> some View {
        Button {
            guard expanded else { return }
            perform()
        } label: {
            railLabel(label, height: height) { HandyGlyph(icon, size: 23) }
                .foregroundStyle(active ? TabletRailPage.amber : Color.white)
                .background(active ? TabletRailPage.amber.opacity(0.14) : Color.clear,
                            in: RoundedRectangle(cornerRadius: 13))
        }
    }

    private func selectTool(_ page: TabletRailPage) {
        let active = page == toolPanel || (page == .picture && toolPanel == .resolution)
        remote.releaseTouchesKeepingBar()
        showTool(active ? nil : page)
    }

    @ViewBuilder private func railItems(generation: UUID, height: CGFloat) -> some View {
        railButton("画面", .picture, height: height, active: toolPanel == .picture || toolPanel == .resolution) {
            selectTool(.picture)
        }
        .accessibilityIdentifier("desktop.picture").measuredForLayoutCheck("picture")
        if canSend {
            railButton("鼠标", .mouse, height: height, active: toolPanel == .mouse) {
                selectTool(.mouse)
            }
            .accessibilityIdentifier("desktop.pointingMode").accessibilityLabel("鼠标与触控")
            .measuredForLayoutCheck("pointingMode")
            railButton("输入", .input, height: height) {
                toolPanel = nil
                remote.beginDirectTyping(generation: generation)
            }
            .accessibilityIdentifier("desktop.quickInput").measuredForLayoutCheck("quickInput")
            if physicalVisible {
                hardwareButton.id(generation).frame(width: 64, height: height)
                    .measuredForLayoutCheck("physicalInput")
            }
        }
        Rectangle().fill(.white.opacity(0.22)).frame(width: 34, height: 1)
            .padding(.vertical, 7).accessibilityHidden(true)
    }

    private func sessionRail(in size: CGSize) -> some View {
        let generation = remote.inputGeneration
        let height = placement.itemHeight(in: size, interactive: canSend, physical: physicalVisible)
        let count: CGFloat = canSend ? (physicalVisible ? 5 : 4) : 2
        let rail = placement.rail(in: size, expanded: expanded, interactive: canSend, physical: physicalVisible)
        let exit = PCMobileStage.disconnect(in: size)
        return ZStack(alignment: .topLeading) {
            connectionGroup(in: size)
            if expanded, let page = toolPanel {
                // Consume the dismissal tap, including in transparent space.
                Color.clear.contentShape(Rectangle())
                    .onTapGesture { showTool(nil) }.accessibilityHidden(true)
                let panel = placement.flyout(in: size, rail: rail, height: page.height(for: remote))
                TabletRailOptions(remote: remote, page: page, generation: generation,
                                  resolutionStatus: remote.resolutionStatus, resolutionLabel: { $0.title },
                                  select: showTool)
                    .frame(width: panel.width, height: panel.height)
                    .measuredForLayoutCheck("railOptions")
                    .position(x: panel.midX, y: panel.midY)
                    .id(page).transition(HandyMotion.slide(reduceMotion, x: 8))
            }
            if expanded {
                Button(role: .destructive) {
                    // A disappearing button may still receive the end of a tap.
                    guard expanded, generation == remote.inputGeneration else { return }
                    toolPanel = nil
                    remote.disconnect()
                } label: {
                    Image(systemName: "power")
                        .font(.system(size: 21, weight: .semibold))
                        .foregroundStyle(Color(red: 1, green: 0.55, blue: 0.51))
                        .frame(width: exit.width, height: exit.height)
                        .background(Color(white: 0.10).opacity(0.94), in: Capsule())
                        .overlay(Capsule().stroke(.white.opacity(0.18)).allowsHitTesting(false))
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("断开连接").accessibilityIdentifier("desktop.disconnect")
                .measuredForLayoutCheck("disconnect")
                .position(x: exit.midX, y: exit.midY)
                .transition(HandyMotion.slide(reduceMotion, y: -8))
            }
            VStack(spacing: 0) {
                if expanded {
                    if rail.height < height * count + 27 {
                        // Very short landscape windows keep collapse pinned.
                        // Scrolling here never reaches the remote pointer.
                        ScrollView {
                            VStack(spacing: 0) { railItems(generation: generation, height: height) }
                        }
                        .frame(height: rail.height - height - 12)
                    } else {
                        railItems(generation: generation, height: height)
                    }
                }
                Group {
                    if expanded {
                        Button { if expanded { toggleRail() } } label: {
                            railLabel("收起", height: height) { HandyGlyph(.pointRight, size: 23) }
                        }
                    } else {
                        Color.clear.overlay(HandyGlyph(.pointLeft))
                            .frame(width: rail.width, height: rail.height).contentShape(Rectangle())
                            .gesture(reposition(in: size, group: false)
                                .exclusively(before: TapGesture().onEnded { if !expanded { toggleRail() } }))
                            .accessibilityElement(children: .ignore)
                            .accessibilityAddTraits(.isButton)
                            .accessibilityAction { toggleRail() }
                            .accessibilityHint("沿右边缘拖动可移开")
                            .accessibilityAdjustableAction { direction in
                                placement = placement.movingHandle(
                                    by: CGSize(width: 0, height: direction == .increment ? -80 : 80), in: size)
                            }
                    }
                }
                .accessibilityIdentifier("工具栏").accessibilityLabel(expanded ? "收起工具栏" : "展开工具栏")
                .measuredForLayoutCheck("collapse")
            }
            .frame(width: rail.width, height: rail.height)
            .foregroundStyle(.white).tint(.white)
            .background(Color(white: 0.10).opacity(0.94), in: RoundedRectangle(cornerRadius: 20))
            .overlay(RoundedRectangle(cornerRadius: 20).stroke(.white.opacity(0.18)).allowsHitTesting(false))
            .shadow(color: .black.opacity(0.23), radius: 9, y: 4)
            .measuredForLayoutCheck("floatingRail")
            .position(x: rail.midX, y: rail.midY)
            // Separate the handle from the open rail. The latter always
            // appears at its own anchor, never flying in from the drag point.
            .id(expanded).transition(HandyMotion.slide(reduceMotion, x: 8))
            if signalPanel.wrappedValue {
                Color.black.opacity(0.12).contentShape(Rectangle())
                    .onTapGesture(perform: hideSignal).accessibilityHidden(true)
                    .transition(reduceMotion ? .identity : .opacity)
                TabletSignalDetails(remote: remote, size: size,
                                    anchor: placement.groupRect(in: size),
                                    close: hideSignal, diagnostics: statistics)
                    .transition(HandyMotion.slide(reduceMotion, y: -8))
            }
        }
        .frame(width: size.width, height: size.height, alignment: .topLeading)
        #if HANDY_ENTRY_CHECK
        .onAppear { if let railSample { toolPanel = railSample } }
        #if targetEnvironment(macCatalyst)
        .onAppear {
            motionFixture?.actions = .init(toggle: toggleRail, select: selectTool,
                                           showSignal: showSignal, hideSignal: hideSignal)
        }
        .onDisappear { motionFixture?.actions = nil }
        .transaction { if $0.animation != nil { motionFixture?.animated = true } }
        #endif
        #endif
        .onChange(of: moving) { active in
            if !active { settleGroup(in: size); handleStart = nil }
        }
        .onChange(of: expanded) { if !$0 { toolPanel = nil } }
        .onChange(of: canSend) { if !$0 && toolPanel == .mouse { toolPanel = nil } }
        .onDisappear { settleGroup(in: size); handleStart = nil; toolPanel = nil; signalPanel.wrappedValue = false }
        .buttonStyle(.plain)
    }

    private func tabletTools(in size: CGSize) -> some View {
        let generation = remote.inputGeneration
        return ZStack(alignment: .topLeading) {
            if expanded {
                if let portrait {
                    TabletPortraitDeck(plan: portrait, generation: generation, remote: remote, palette: palette,
                                       batch: { beginBatch(generation) }) {
                        portraitStats(.summary, width: portrait.details.width)
                    }
                }
                tabletHeader(size: size, generation: generation)
                if physicalVisible {
                    hardwareButton
                        .id(generation).frame(width: 64, height: 44)
                        .handyPanel(12).measuredForLayoutCheck("physicalInput")
                        .position(x: size.width - 44, y: 80)
                }
            } else {
                let handle = PCMobileStage.handle(in: size)
                Button { expanded = true } label: {
                    Image(systemName: "chevron.left").font(.body.weight(.semibold))
                        .frame(width: 30, height: 54)
                        .background(palette.rail.opacity(0.92), in: Capsule())
                        .frame(width: handle.width, height: handle.height).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("展开工具栏").accessibilityIdentifier("工具栏")
                .measuredForLayoutCheck("collapse")
                .position(x: handle.midX, y: handle.midY)
            }
        }
        .frame(width: size.width, height: size.height, alignment: .topLeading)
        .foregroundStyle(palette.ink)
    }

    private func tabletHeader(size: CGSize, generation: UUID) -> some View {
        let narrow = size.width < 850
        let width: CGFloat = narrow ? 66 : 78
        let title = remote.deviceLabel()
        return HStack(spacing: 0) {
            Button(role: .destructive) { remote.disconnect() } label: {
                Image(systemName: "chevron.left").frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityLabel("断开").measuredForLayoutCheck("disconnect")
            Text(verbatim: title)
                .font(.body.weight(.semibold)).lineLimit(1).truncationMode(.middle)
                .frame(maxWidth: narrow ? 120 : 210, alignment: .leading)
                .privacySensitive().measuredForLayoutCheck("tabletName")
            statisticsButton(.summary)
                .popover(isPresented: $tabletStatistics) {
                    VStack(spacing: 12) {
                        HStack {
                            Text("连接状态").font(.headline)
                            Spacer()
                            Button("完成") { tabletStatistics = false }.frame(minHeight: 44)
                        }
                        ScrollView { statistics().frame(maxWidth: .infinity, alignment: .leading) }
                    }
                    .padding(16)
                    .frame(width: 384, height: min(size.height - 100, 520))
                }
            Spacer(minLength: 0)
            Menu { pictureItems(generation) } label: {
                TabletSessionLabel(title: "画面", width: width) { HandyGlyph(.picture, size: 19) }
            }
            .accessibilityIdentifier("desktop.picture").measuredForLayoutCheck("picture")
            mouseSwitch(width: narrow ? 80 : 94, icon: true, generation: generation)
            Button { remote.beginShortcuts(generation: generation) } label: {
                TabletSessionLabel(title: "快捷键", width: width + 14) { Image(systemName: "command") }
            }
            .measuredForLayoutCheck("shortcuts")
            if portrait == nil {
                inputMenu(size: CGSize(width: width, height: 44), generation: generation)
                    .measuredForLayoutCheck("quickInput")
            }
            if remote.canOpenFiles {
                Button {
                    guard generation == remote.inputGeneration else { return }
                    remote.openFiles()
                } label: {
                    TabletSessionLabel(title: "文件", width: width) { Image(systemName: "folder") }
                }
                .accessibilityLabel("文件传输").accessibilityIdentifier("desktop.files")
                .measuredForLayoutCheck("tabletFiles")
            }
            moreMenu(generation: generation, tablet: true).measuredForLayoutCheck("more")
            Button {
                remote.releaseInputs()
                expanded = false
            } label: {
                Image(systemName: "arrow.up.left.and.arrow.down.right")
                    .frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityIdentifier("工具栏").accessibilityLabel("全屏")
            .accessibilityHint("收起工具栏，轻点右侧把手恢复")
            .measuredForLayoutCheck("collapse")
        }
        .padding(.horizontal, 6)
        .frame(width: size.width, height: PCMobileStage.headerHeight)
        .buttonStyle(.plain)
        .tint(palette.ink).foregroundStyle(palette.ink)
        .background(palette.rail)
        .measuredForLayoutCheck("toolbar")
        .measuredForLayoutCheck("panel")
    }

    private func desktopTools(_ layout: PCMobileToolbar, size: CGSize) -> some View {
        let generation = remote.inputGeneration
        let rect = layout.bar
        let key = portrait.map { CGRect(x: $0.dock.width - 108, y: $0.dock.midY - 24, width: 96, height: 48) }
            ?? layout.keyboard
        return ZStack(alignment: .topLeading) {
            if let portrait { portraitDeck(portrait, status: layout.status, input: key, generation: generation) }
            if expanded {
                HStack(spacing: 0) {
                    Button(role: .destructive) { remote.disconnect() } label: {
                        barLabel("返回", layout) { Image(systemName: "chevron.left") }
                    }
                    .accessibilityLabel("断开")
                    .foregroundStyle(palette.warning)
                    .measuredForLayoutCheck("disconnect")
                    mouseSwitch(width: layout.mouseWidth, icon: layout.icons, generation: generation)
                    if layout.hasClipboard {
                        Button {
                            remote.beginActions(at: .clipboard, generation: generation)
                        } label: {
                            barLabel("剪贴板", layout, width: layout.clipboardWidth) { Image(systemName: "doc.on.clipboard") }
                        }
                        .accessibilityIdentifier("desktop.clipboard")
                        .measuredForLayoutCheck("clipboard")
                    }
                    if layout.hasPicture { pictureMenu(layout, generation: generation) }
                    moreMenu(generation: generation, bar: layout)
                        .measuredForLayoutCheck("more")
                    if layout.hasShortcuts {
                        Button { remote.beginShortcuts(generation: generation) } label: {
                            barLabel("快捷键", layout, width: layout.shortcutWidth) { Image(systemName: "command") }
                        }
                        .measuredForLayoutCheck("shortcuts")
                    }
                    statisticsButton(layout.status)
                    Button { expanded = false } label: {
                        barLabel("全屏", layout) { Image(systemName: "arrow.up.left.and.arrow.down.right") }
                    }
                    .accessibilityIdentifier("工具栏")
                    .accessibilityLabel("全屏")
                    .accessibilityHint("收起工具栏，右侧轻点工具恢复")
                    .measuredForLayoutCheck("collapse")
                }
                .buttonStyle(.plain)
                .frame(width: rect.width, height: rect.height)
                .measuredForLayoutCheck("toolbar")
                .handyPanel(14)
                .measuredForLayoutCheck("panel")
                .position(x: rect.midX, y: rect.midY)
            } else {
                Button { expanded = true } label: {
                    Text("工具").font(.caption.weight(.semibold))
                        .frame(width: 48, height: 44).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .handyPanel(14)
                .accessibilityIdentifier("工具栏")
                .accessibilityHint("展开桌面工具栏")
                .measuredForLayoutCheck("collapse")
                .position(x: size.width - 32, y: min(size.height / 2, key.minY - 30))
            }
            if physicalVisible {
                hardwareButton
                    .id(generation)
                    .frame(width: 64, height: 44)
                    .handyPanel(12)
                    .measuredForLayoutCheck("physicalInput")
                    .position(x: key.minX - 40, y: key.midY)
            }
            inputMenu(size: key.size, generation: generation)
                .measuredForLayoutCheck("quickInput")
                .position(x: key.midX, y: key.midY)
        }
    }

    /// The gesture guide is transparent to touches. Only the area above
    /// the key rows routes motion. A tap on a key cannot move the pointer.
    @ViewBuilder private func portraitStats(_ status: PCMobileLayout.Status, width: CGFloat) -> some View {
        if let image = remote.frame?.image {
            Text(verbatim: "\(image.width) × \(image.height)").layoutPriority(1)
        }
        if width >= 440, let codec = remote.metrics?.codec, !codec.isEmpty {
            Text(verbatim: codec)
        }
        Spacer(minLength: 0)
        // The bar already shows traffic at 76 pt and both rates at 164 pt.
        // Only label transport RTT when a sample exists, never as display lag.
        if let rates = remote.activeRateLabels {
            if status == .summary, let metrics = remote.metrics {
                if let strategy = metrics.reportedStrategy { Text(verbatim: strategy.title) }
                if let rtt = DesktopTimingLabels(metrics, splitInput: false).pictureRTT {
                    Text(verbatim: rtt)
                }
            } else {
                if status == .icon, let traffic = rates.compactTraffic { Text(verbatim: traffic) }
                if let fps = rates.accepted { Text(verbatim: fps) }
            }
        }
    }

    private func portraitDeck(_ plan: PCMobilePortrait, status: PCMobileLayout.Status,
                              input: CGRect, generation: UUID) -> some View {
        let mac = remote.features?.macOS == true
        let keys = RemoteShortcut.common(mac: mac, localPaste: true)
        let send = remote.routedInput
        let footer = plan.dock
        let mouseWidth = min(210, input.minX - (physicalVisible ? 100 : 24))
        return ZStack(alignment: .topLeading) {
            palette.canvas
                .frame(width: footer.width, height: footer.maxY - plan.media.maxY)
                .position(x: footer.midX, y: (plan.media.maxY + footer.maxY) / 2)
                .allowsHitTesting(false)
            HStack(spacing: 10) {
                portraitStats(status, width: plan.details.width)
            }
            .font(.caption.monospacedDigit()).lineLimit(1).minimumScaleFactor(0.74)
            .foregroundStyle(palette.muted)
            .padding(.horizontal, 16)
            .frame(width: plan.details.width, height: plan.details.height)
            .position(x: plan.details.midX, y: plan.details.midY)
            .allowsHitTesting(false)

            VStack(spacing: 6) {
                if plan.pad.height >= 124 {
                    Image(systemName: "hand.point.up.left").font(.title2).foregroundStyle(palette.accent)
                }
                Text("单指移动 · 双指滚动").font(.subheadline.weight(.medium))
                Text("轻点左击 · 双指轻点右击 · 按稳后拖动").font(.caption).foregroundStyle(palette.muted)
            }
            .lineLimit(1).minimumScaleFactor(0.7).padding(.horizontal, 8)
            .frame(width: plan.pad.width - 24, height: plan.pad.height - 8)
            .background(palette.rail, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(palette.border))
            .frame(width: plan.pad.width, height: plan.pad.height)
            .measuredForLayoutCheck("portraitPad")
            .position(x: plan.pad.midX, y: plan.pad.midY)
            .allowsHitTesting(false)

            VStack(spacing: 8) {
                ForEach(0..<plan.rows, id: \.self) { row in
                    HStack(spacing: 8) {
                        ForEach(keys.dropFirst(row * 3).prefix(3)) { item in
                            Button {
                                guard generation == remote.inputGeneration, remote.mobilePointing == .mouse,
                                      remote.features?.macOS == mac, canSend else { return }
                                if item.id == "paste" { remote.pasteLocal(generation: generation) }
                                else { PCKeys.chord(item.keys).forEach(send) }
                            } label: {
                                VStack(spacing: 2) {
                                    Text(item.title).font(.subheadline.weight(.medium))
                                    if plan.keys.height > 60 {
                                        Text(item.hint).font(.caption.monospaced()).foregroundStyle(palette.muted)
                                    }
                                }
                                .lineLimit(1).minimumScaleFactor(0.72)
                                .frame(maxWidth: .infinity, maxHeight: .infinity)
                                .background(palette.surface, in: RoundedRectangle(cornerRadius: 10))
                                .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(palette.border))
                                .contentShape(Rectangle())
                            }
                            .accessibilityIdentifier("desktop.portrait." + item.id)
                            .accessibilityLabel(Text(verbatim: item.title + " " + item.hint))
                            .measuredForLayoutCheck("portrait." + item.id)
                        }
                    }
                }
            }
            .padding(.horizontal, 12).padding(.vertical, 5)
            .frame(width: plan.keys.width, height: plan.keys.height)
            .position(x: plan.keys.midX, y: plan.keys.midY)

            if mouseWidth >= 96 {
                HStack(spacing: 8) {
                    ForEach([1, 3], id: \.self) { button in
                        Button {
                            guard generation == remote.inputGeneration, remote.mobilePointing == .mouse,
                                  canSend else { return }
                            send(.button(button, true))
                            send(.button(button, false))
                        } label: {
                            Text(button == 1 ? "左键" : "右键").font(.callout)
                                .lineLimit(1).minimumScaleFactor(0.75)
                                .frame(maxWidth: .infinity, minHeight: 48)
                                .background(palette.tint, in: RoundedRectangle(cornerRadius: 10))
                                .contentShape(Rectangle())
                        }
                        .measuredForLayoutCheck(button == 1 ? "portraitLeft" : "portraitRight")
                    }
                }
                .frame(width: mouseWidth)
                .position(x: 12 + mouseWidth / 2, y: input.midY)
            }
        }
        .foregroundStyle(palette.ink)
        .buttonStyle(.plain)
    }

    private func barLabel<Icon: View>(_ title: String, _ layout: PCMobileToolbar,
                                     width: CGFloat? = nil, @ViewBuilder icon: () -> Icon) -> some View {
        HStack(spacing: 4) {
            if layout.icons { icon().accessibilityHidden(true) }
            Text(verbatim: title)
        }
        .font(.callout.weight(.medium)).lineLimit(1).minimumScaleFactor(0.72)
        .frame(width: width ?? layout.width, height: 44).contentShape(Rectangle())
    }

    private func mouseSwitch(width: CGFloat, icon: Bool, generation: UUID) -> some View {
        let active = remote.mobilePointing == .mouse
        let name = remote.mobilePointing.title
        let title = active ? "鼠标" : "触控"
        return Menu { mouseItems(generation) } label: {
            HStack(spacing: 3) {
                if icon { HandyGlyph(.mouse, size: 18) }
                Text(verbatim: title).lineLimit(width < 56 ? 2 : 1)
                    .minimumScaleFactor(0.65).multilineTextAlignment(.center)
            }
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(tabletBar ? (active ? palette.accent : palette.ink) : (active ? palette.onAccent : palette.accent))
            .frame(width: width - 2, height: tabletBar ? 40 : 34)
            .background(tabletBar ? (active ? palette.tint : .clear) : (active ? palette.accent : palette.accent.opacity(0.12)),
                        in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .frame(width: width, height: 44).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: name))
        .accessibilityIdentifier("desktop.pointingMode")
        .accessibilityValue(Text(verbatim: remote.pointerSize.title))
        .accessibilityHint("选择鼠标或触控并设置当前模式")
        .measuredForLayoutCheck("pointingMode")
    }

    private func pictureMenu(_ layout: PCMobileToolbar, generation: UUID) -> some View {
        Menu { pictureItems(generation) } label: {
            barLabel("画面", layout) { HandyGlyph(.picture, size: 19) }
        }
        .accessibilityIdentifier("desktop.picture")
        .measuredForLayoutCheck("picture")
    }

    @ViewBuilder private func pictureItems(_ generation: UUID) -> some View {
        SessionPictureOptions(remote: remote, generation: generation, showRate: !quickKeyboard)
        Divider()
        SessionResolutionOptions(remote: remote, generation: generation)
        if !quickKeyboard {
            Divider()
            Button(stretch ? "保持比例" : "铺满画面") {
                guard generation == remote.inputGeneration else { return }
                remote.releaseInputs()
                stretch.toggle()
            }
            Button(remote.desktopZoom.scale > 1 ? "平移与缩放" : "浏览与缩放") {
                remote.beginZoom(generation: generation)
            }
            .accessibilityIdentifier("desktop.zoom")
        }
        if remote.desktopZoom.scale > 1 {
            Button("还原画面") { remote.zoomFromTouch(DesktopZoom(), generation: generation) }
        }
    }

    @ViewBuilder private func mouseItems(_ generation: UUID) -> some View {
        if remote.mode == .desktop && canSend {
            Picker("操作方式", selection: Binding(get: { remote.mobilePointing }, set: {
                remote.setPointing($0, generation: generation)
            })) {
                Text("使用鼠标").tag(MobilePointing.mouse)
                Text("使用触控").tag(MobilePointing.direct)
            }
            Divider()
            if remote.mobilePointing == .mouse {
                Toggle("悬停（Hover）", isOn: Binding(get: { remote.mouseHover }, set: {
                    remote.setMouseHover($0, generation: generation)
                }))
                .accessibilityIdentifier("desktop.mouseHover")
                .accessibilityHint("关闭后在本地移动，点击、拖动或滚动时同步位置")
            } else {
                Toggle("显示鼠标", isOn: Binding(get: { remote.touchShowsMouse }, set: {
                    remote.setTouchShowsMouse($0, generation: generation)
                }))
                .accessibilityIdentifier("desktop.showPointer")
            }
            cursorSizes(generation)
        }
    }

    @ViewBuilder private func cursorSizes(_ generation: UUID) -> some View {
        Menu("光标大小") {
            ForEach(PCMobilePointerSize.allCases, id: \.self) { size in
                Button {
                    guard generation == remote.inputGeneration else { return }
                    remote.pointerSize = size
                } label: {
                    if size == remote.pointerSize {
                        Label(size.title, systemImage: "checkmark")
                    } else { Text(verbatim: size.title) }
                }
            }
        }
    }

    @ViewBuilder private func pointerExtras(_ generation: UUID) -> some View {
        if !quickKeyboard && remote.mode == .desktop && canSend {
            Menu("体感灵敏度") {
                Picker("体感灵敏度", selection: $remote.motionResponse) {
                    Text("精细").tag(PCMotionPointer.Response.fine)
                    Text("标准").tag(PCMotionPointer.Response.standard)
                    Text("快速").tag(PCMotionPointer.Response.fast)
                }
            }
            Button(showPad ? "收起浮动触控板" : "浮动触控板与体感") {
                guard generation == remote.inputGeneration else { return }
                showPad.toggle()
            }
            .accessibilityIdentifier("desktop.floatingPad")
            Button("全屏触控板") { remote.beginFullPad(generation: generation) }
                .accessibilityIdentifier("desktop.fullPad")
        }
    }

    private func moreMenu(generation: UUID, bar: PCMobileToolbar? = nil, tablet: Bool = false) -> some View {
        Menu {
            if !floating, let workspace { SessionMenuContents(workspace: workspace) }
            if tablet && remote.canExchangeClipboard {
                Button("剪贴板") { remote.beginActions(at: .clipboard, generation: generation) }
            }
            if tablet && portrait != nil {
                ForEach([1, 3], id: \.self) { button in
                    Button(button == 1 ? "左键" : "右键") {
                        guard generation == remote.inputGeneration, canSend, remote.mobilePointing == .mouse else { return }
                        let send = remote.routedInput
                        send(.button(button, true))
                        send(.button(button, false))
                    }
                }
            }
            if !tablet && bar?.hasPicture != true {
                Menu("画面") { pictureItems(generation) }.accessibilityIdentifier("desktop.picture")
            }
            if let bar {
                if !bar.hasShortcuts {
                    Button("快捷键") { remote.beginShortcuts(generation: generation) }
                }
                if !bar.hasClipboard && remote.canExchangeClipboard {
                    Button("剪贴板") { remote.beginActions(at: .clipboard, generation: generation) }
                }
            }
            if !quickKeyboard && remote.mode == .desktop && canSend {
                Menu("触控板与体感") { pointerExtras(generation) }
            }
            if !quickKeyboard, #available(iOS 16, *) {
                Button("旋转画面") {
                    guard generation == remote.inputGeneration, remote.mode.displays else { return }
                    remote.releaseInputs()
                    rotation.rotate { rotationHint = true }
                }
                .accessibilityIdentifier("desktop.rotate")
            }
            if canSend && !quickKeyboard {
                Button("组合与语音") { remote.beginActions(at: .recipes, generation: generation) }
                    .accessibilityIdentifier("desktop.actions")
            }
            if !tablet {
                Button("连接状态") {
                    guard generation == remote.inputGeneration else { return }
                    showStatistics.toggle()
                }
            }
        } label: {
            if floating { railLabel("更多") { Image(systemName: "ellipsis").font(.body.weight(.medium)) } }
            else if tablet { Image(systemName: "ellipsis").frame(width: 44, height: 44).contentShape(Rectangle()) }
            else if let bar { barLabel("更多", bar) { Image(systemName: "ellipsis.circle") } }
            else { Image(systemName: "ellipsis.circle").frame(width: 44, height: 44).contentShape(Rectangle()) }
        }
        .accessibilityLabel("更多")
        .accessibilityIdentifier("desktop.more")
    }

    private func inputMenu(size: CGSize, generation: UUID) -> some View {
        Group {
            if quickKeyboard {
                Button { remote.beginDirectTyping(generation: generation) } label: { inputLabel(size) }
            } else if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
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
        .accessibilityHint(quickKeyboard ? "打开虚拟键盘和功能栏" : "虚拟键盘、快捷键、文字和语音输入或实体键位")
        .accessibilityIdentifier("desktop.quickInput")
        .buttonStyle(.plain)
        .onChange(of: generation) { _ in legacyInput = nil }
        .onDisappear { legacyInput = nil }
    }

    #if targetEnvironment(macCatalyst) && HANDY_ENTRY_CHECK
    @Environment(\.tabletWindow) private var tabletWindow
    #endif

    private var quickKeyboard: Bool {
        #if targetEnvironment(macCatalyst) && HANDY_ENTRY_CHECK
        // The hidden host reports an iPad idiom even for the phone fixtures.
        floating || tabletBar || tabletWindow
        #else
        floating || tabletBar || UIDevice.current.userInterfaceIdiom == .pad
        #endif
    }

    @ViewBuilder private func inputLabel(_ size: CGSize) -> some View {
        if floating {
            railLabel("输入") { HandyGlyph(.input, size: 23) }
        } else if tabletBar {
            TabletSessionLabel(title: "输入", width: size.width) { HandyGlyph(.input, size: 19) }
        } else {
            compactInputLabel(size)
        }
    }

    private func compactInputLabel(_ size: CGSize) -> some View {
        Group {
            if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
                ViewThatFits(in: .horizontal) {
                    Label { Text("输入") } icon: { HandyGlyph(.input, size: 19) }.fixedSize()
                    HandyGlyph(.input, size: 19)
                }
            } else if size.width >= 92 && textSize <= .large {
                Label { Text("输入") } icon: { HandyGlyph(.input, size: 19) }.lineLimit(1)
            } else {
                HandyGlyph(.input, size: 19)
            }
        }
        .font(.callout.weight(.medium))
        .foregroundStyle(palette.onAccent)
        .padding(.horizontal, 8)
        .frame(width: size.width, height: size.height)
        .background(palette.accent, in: Capsule())
        .contentShape(Rectangle())
    }

    private func beginBatch(_ generation: UUID) {
        guard let key = remote.prepareBatch(generation: generation) else { return }
        showStatistics = false
        showDraft = true
        focusDraft(key)
        expanded = true
    }

    @ViewBuilder private func inputItems(generation: UUID) -> some View {
        Button { remote.beginDirectTyping(generation: generation) } label: {
            Label("虚拟键盘", systemImage: "keyboard")
        }
        if remote.mode == .desktop || remote.mode == .control {
            Button { remote.beginShortcuts(generation: generation) } label: {
                Label("快捷键", systemImage: "command")
            }
        }
        Button { beginBatch(generation) } label: {
            Label("批量输出", systemImage: "doc.text")
        }
        Button { remote.beginActions(at: .voice, generation: generation) } label: {
            Label("语音输入", systemImage: "mic")
        }
        if remote.mode == .desktop || remote.mode == .control {
            Button {
                guard generation == remote.inputGeneration, canSend, !remote.isTemporary else { return }
                // Retire both the physical responder and any held remote keys
                // before editing. Saving never enables live forwarding.
                remote.releaseInputs()
                editingLayout = keyDestination
            } label: {
                Label("自定义实体键位", systemImage: "keyboard")
            }
            .accessibilityIdentifier("desktop.keyLayout")
        }
    }

    private var fullPad: some View {
        let generation = remote.inputGeneration
        let surface: PCTouchGesture.Surface
        if remote.mode == .desktop, let frame = remote.frame {
            surface = .desktop(width: frame.image.width, height: frame.image.height, stretch: stretch)
        } else { surface = .trackpad }
        return ZStack(alignment: .topTrailing) {
            MobileTouchSurface(surface: surface, macTarget: remote.features?.macOS,
                               zoom: remote.desktopZoom, relativeTouches: true,
                               zoomChanged: { remote.zoomFromTouch($0, generation: generation) },
                               send: remote.routedPadInput)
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
                if remote.displayFrames.pointer != nil {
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
        #if os(iOS)
        .background(PanelTouchRegion())
        #endif
        .padding(6)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
    }

    private func fitButton(iconOnly: Bool) -> some View {
        Button {
            // Stop the old gesture before switching both the image and the touch map.
            remote.releaseInputs()
            stretch.toggle()
        } label: {
            let title = stretch ? "恢复等比" : "铺满窗口"
            let icon = stretch ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right"
            if iconOnly {
                Image(systemName: icon).accessibilityLabel(Text(verbatim: title))
                    .frame(width: 44, height: 44).contentShape(Rectangle())
            } else if #available(iOS 16, macCatalyst 16, *), !HandyLayout.exerciseIOS15 {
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
extension PCMobilePointerSize {
    var shortTitle: String {
        switch self {
        case .fine: return "小"
        case .standard: return "标准"
        case .prominent: return "大"
        }
    }

    var title: String {
        switch self {
        case .fine: return "精细（小）"
        case .standard: return "标准"
        case .prominent: return "醒目（大）"
        }
    }
}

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
        #if HANDY_HIDDEN_VIDEO
        // The layout suite installs one UIView per key. Keep those geometry
        // probes out of the separate frame-time and process-memory runs.
        self
        #elseif HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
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
