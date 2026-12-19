import SwiftUI
import OfficeDisplayCore

extension PCDisplayResolution {
    var title: String {
        guard let pixels else { return "电脑原始分辨率" }
        return "\(pixels.width) × \(pixels.height)" + (self == .tablet ? " · 4∶3" : "")
    }
}

extension Remote {
    var resolutionStatus: String {
        guard let result = metrics?.reportedResolution else { return "等待电脑确认分辨率" }
        let dimensions = "\(result.width) × \(result.height)"
        let target = metrics?.requestedResolution.pixels
        switch result.reason {
        case .failed, .unavailable, .noMatch, .rejected: return "未能切换 · 当前 \(dimensions)"
        case .nearest: return "就近匹配 · 实际 \(dimensions)"
        case .local: return "电脑已在本地调整分辨率"
        default:
            if let target, target.width != result.width || target.height != result.height {
                return "请求 \(target.width) × \(target.height) · 实际 \(dimensions)"
            }
            return "当前 \(dimensions)"
        }
    }

    var resolutionScope: String {
        savedResolution == .original
            ? "本次临时调整。可在设备的画面设置中记住分辨率。"
            : "本机会记住选择。选原始分辨率可取消记忆。"
    }
}

/// Reuse exactly the same list and permissions in the Mac and phone menus.
struct SessionResolutionOptions: View {
    @ObservedObject var remote: Remote
    let generation: UUID

    var body: some View {
        if let frame = remote.frame {
            Text("接收画面  \(frame.image.width) × \(frame.image.height)")
        }
        if remote.canChangeDisplayResolution {
            Menu {
                Text(verbatim: remote.resolutionScope)
                ForEach(PCDisplayResolution.allCases, id: \.self) { value in
                    Button { remote.changeDisplayResolution(value, generation: generation) } label: {
                        if value == (remote.metrics?.requestedResolution ?? .original) {
                            Label(value.title, systemImage: "checkmark")
                        } else { Text(verbatim: value.title) }
                    }
                    .accessibilityIdentifier("desktop.resolution." + String(value.pixels?.width ?? 0))
                }
                Text(verbatim: remote.resolutionStatus)
            } label: {
                Label("调整分辨率", systemImage: "display")
            }
            .accessibilityIdentifier("desktop.resolution")
        } else if remote.metrics?.reportedResolution?.reason == .local {
            Text("电脑已在本地调整分辨率")
        }
    }
}

struct DevicePictureSettings: View {
    @ObservedObject var remote: Remote
    let selection: Remote.PictureSelection
    @State private var draft: PCPicturePreference
    @State private var more = false
    @State private var changed = false
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme
    private var palette: HandyPalette { HandyPalette(scheme: scheme) }

    init(remote: Remote, selection: Remote.PictureSelection, showMore: Bool = false) {
        _more = State(initialValue: showMore)
        self.remote = remote
        self.selection = selection
        _draft = State(initialValue: selection.value)
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("取消") { dismiss() }.frame(minWidth: 44, minHeight: 44)
                Spacer()
                Text("画面").font(.headline).foregroundStyle(palette.ink)
                Spacer()
                Button("保存") {
                    if remote.savePicture(draft, for: selection) { dismiss() } else { changed = true }
                }
                .font(.body.weight(.semibold)).frame(minWidth: 44, minHeight: 44)
                .accessibilityIdentifier("picture.save")
            }.buttonStyle(.plain).foregroundStyle(palette.accent)
                .padding(.horizontal, 16).padding(.vertical, 6)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    HStack(spacing: 14) {
                        Image(systemName: "display").font(.title2).foregroundStyle(palette.accent)
                            .frame(width: 48, height: 48).background(palette.tint, in: RoundedRectangle(cornerRadius: 14))
                        VStack(alignment: .leading, spacing: 4) {
                            Text(verbatim: remote.deviceLabel(selection.host)).font(.headline).lineLimit(2)
                            Text("保存在本机，下次连接这台电脑时生效。")
                                .font(.footnote).foregroundStyle(palette.muted)
                        }
                    }
                    card {
                        menuRow("画面策略") {
                            Picker("画面策略", selection: $draft.strategy) {
                                Text("跟随默认设置").tag(PCStrategy?.none)
                                ForEach(PCStrategy.ordered, id: \.self) { value in
                                    Text(verbatim: value.title).tag(Optional(value))
                                }
                            }.labelsHidden().pickerStyle(.menu).accessibilityIdentifier("picture.strategy")
                        }
                        if selection.windows {
                            Divider()
                            menuRow("桌面分辨率") {
                                Picker("桌面分辨率", selection: $draft.resolution) {
                                    ForEach(PCDisplayResolution.allCases, id: \.self) { value in
                                        Text(verbatim: value.pixels.map { "\($0.width) × \($0.height)" } ?? "原始分辨率").tag(value)
                                    }
                                }.labelsHidden().pickerStyle(.menu).accessibilityIdentifier("picture.resolution")
                            }
                            .measuredForLayoutCheck("deviceResolution")
                            Text("连接时临时调整 Windows 桌面，断开后由电脑恢复。选择原始分辨率可取消记忆。")
                                .font(.footnote).foregroundStyle(palette.muted)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    card {
                        DisclosureGroup("更多设置", isExpanded: $more) {
                            VStack(alignment: .leading, spacing: 10) {
                                Text("远程画面刷新率").font(.subheadline.weight(.medium))
                                HStack(spacing: 6) {
                                    ForEach(PCRefreshLimit.allCases, id: \.self) { limit in
                                        let selected = draft.refresh == limit
                                        Button { draft.refresh = limit } label: {
                                            Text(verbatim: limit == .automatic ? "自动" : "\(limit.rawValue) 帧/秒")
                                                .font(.footnote.weight(.medium)).lineLimit(1).minimumScaleFactor(0.75)
                                                .frame(maxWidth: .infinity, minHeight: 44)
                                                .foregroundStyle(selected ? palette.onAccent : palette.ink)
                                                .background(selected ? palette.accent : palette.rail, in: RoundedRectangle(cornerRadius: 11))
                                                .contentShape(Rectangle())
                                        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
                                    }
                                }
                                .accessibilityIdentifier("picture.refresh").measuredForLayoutCheck("deviceRefresh")
                                Text("限制本机每秒显示的远程画面数。实际帧率取决于画面变化和网络。")
                                    .font(.footnote).foregroundStyle(palette.muted)
                                    .fixedSize(horizontal: false, vertical: true)
                            }.padding(.vertical, 12)
                        }
                        .frame(minHeight: 44)
                    }
                }.padding(20).frame(maxWidth: 560)
            }
        }
        .tint(palette.accent).foregroundStyle(palette.ink).background(palette.canvas)
        .alert("电脑配对或画面设置已变化", isPresented: $changed) {
            Button("知道了") { dismiss() }
        } message: {
            Text("没有保存更改。请重新选择电脑。")
        }
        #if os(macOS)
        .frame(width: 500, height: 530)
        #endif
    }

    private func menuRow<Content: View>(_ title: String, @ViewBuilder _ menu: () -> Content) -> some View {
        HStack(spacing: 4) {
            Text(verbatim: title).font(.subheadline).fixedSize(horizontal: true, vertical: false)
            Spacer(minLength: 2)
            menu().font(.subheadline).lineLimit(1).minimumScaleFactor(0.8)
        }.frame(minHeight: 44)
    }

    private func card<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 16, style: .continuous)
        return VStack(alignment: .leading, spacing: 8, content: content)
            .padding(.horizontal, 16).padding(.vertical, 10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.surface, in: shape).overlay(shape.stroke(palette.border))
    }
}
