#if os(iOS)
import OfficeDisplayCore
import SwiftUI

/// Uses the same generation and key codes as the expanded shortcut panel.
extension RemoteShortcut {
    static func tablet(mac: Bool) -> [Self] {
        var keys = common(mac: mac)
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

/// These are sampled traffic, accepted frames and TCP RTT. No host, address
/// or credentials need to be visible on the remote desktop.
struct TabletSignalDetails<Options: View, Diagnostics: View>: View {
    @ObservedObject var remote: Remote
    let close: () -> Void
    @ViewBuilder let options: () -> Options
    @ViewBuilder let diagnostics: () -> Diagnostics
    @State private var revealing = false

    private var rtt: String {
        guard let value = remote.metrics?.transport.primaryMS, value.isFinite, value >= 0 else { return "—" }
        return value < 1 ? "<1 ms" : String(format: "%.0f ms", value)
    }

    private func metric(_ title: String, _ value: String, icon: String) -> some View {
        HStack {
            Label(title, systemImage: icon).foregroundStyle(.secondary)
            Spacer()
            Text(verbatim: value).monospacedDigit()
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(revealing ? "连接诊断" : "连接状态").font(.headline)
                Spacer()
                Button("完成", action: close).frame(minWidth: 44, minHeight: 44)
            }
            if revealing {
                ScrollView { diagnostics().frame(maxWidth: .infinity, alignment: .leading) }
            } else {
                metric("TCP 往返", rtt, icon: "arrow.left.arrow.right")
                metric("下载", remote.activeRateLabels?.download ?? "—", icon: "arrow.down")
                metric("接收帧率", remote.activeRateLabels?.pictureRate ?? "—", icon: "rectangle.stack")
                Divider()
            }
            HStack {
                if !revealing {
                    Menu { options() } label: { Label("画面", systemImage: "slider.horizontal.3").frame(minHeight: 44) }
                        .accessibilityIdentifier("desktop.signalPicture")
                }
                Spacer()
                Button(revealing ? "返回简要信息" : "详细诊断") { revealing.toggle() }
                    .frame(minHeight: 44)
            }
        }
        .padding(.horizontal, 18).padding(.vertical, 8)
        .frame(width: revealing ? 380 : 304, height: revealing ? 410 : nil)
        .accessibilityIdentifier("desktop.signalSummary")
    }
}

struct TabletSessionLabel: View {
    let title, symbol: String
    let width: CGFloat

    var body: some View {
        HStack(spacing: 5) {
            Image(systemName: symbol).accessibilityHidden(true)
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
