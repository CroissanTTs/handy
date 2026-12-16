import OfficeDisplayCore
import SwiftUI
#if os(macOS)
import AppKit
#else
import UIKit
#endif

/// Native pasteboards are touched only after a user gesture or an operation
/// on an expressly authorized host clipboard channel.
@MainActor
enum DeviceClipboard {
    #if os(macOS)
    static func read() throws -> String {
        guard let value = NSPasteboard.general.string(forType: .string) else { throw PCClipboardError.local }
        return try PCClipboardValue(text: value).text
    }

    /// Construct a local RTF representation from validated text and three style bits.
    /// No remote RTF, HTML, file paths, font names or attachments are interpreted.
    static func item(_ value: PCClipboardValue) throws -> NSPasteboardItem {
        let item = NSPasteboardItem()
        guard item.setString(value.text, forType: .string) else { throw PCClipboardError.local }
        if !value.runs.isEmpty {
            let font = NSFont.systemFont(ofSize: 13)
            let output = NSMutableAttributedString(string: value.text, attributes: [.font: font])
            for run in value.runs {
                let range = NSRange(location: run.start, length: run.length)
                var styled = font
                if run.style & 1 != 0 { styled = NSFontManager.shared.convert(styled, toHaveTrait: .boldFontMask) }
                if run.style & 2 != 0 { styled = NSFontManager.shared.convert(styled, toHaveTrait: .italicFontMask) }
                output.addAttribute(.font, value: styled, range: range)
                if run.style & 4 != 0 {
                    output.addAttribute(.underlineStyle, value: NSUnderlineStyle.single.rawValue, range: range)
                }
            }
            let data = try output.data(from: NSRange(location: 0, length: output.length),
                                       documentAttributes: [.documentType: NSAttributedString.DocumentType.rtf])
            guard item.setData(data, forType: .rtf) else { throw PCClipboardError.local }
        }
        return item
    }
    #endif

    static func write(_ value: PCClipboardValue) throws {
        #if os(macOS)
        let object = try item(value)
        let board = NSPasteboard.general
        board.clearContents()
        guard board.writeObjects([object]) else { throw PCClipboardError.local }
        #else
        UIPasteboard.general.setItems([["public.utf8-plain-text": value.text]], options: [.localOnly: true])
        #endif
    }
}

@MainActor
struct ClipboardPanel: View {
    @ObservedObject var remote: Remote
    let token: UUID
    @State private var text = ""
    @State private var style = 0
    @State private var message = ""
    @State private var operation: Task<Void, Never>?
    @State private var attempt: UUID?
    @State private var confirmRead = false

    private var available: Bool { remote.canExchangeClipboard && remote.actionToken == token }
    private var canStyle: Bool { remote.features?.styledClipboard == true }
    private var inProgress: Bool { operation != nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("每次只交换一次。读取远端会替换下方草稿，不会自动改写本机剪贴板。")
                .font(.callout).foregroundStyle(.secondary)
            HStack {
                #if os(macOS)
                Button("读本机文字") {
                    do { replace(try DeviceClipboard.read()) }
                    catch { message = error.localizedDescription }
                }
                #else
                if #available(iOS 16, macCatalyst 16, *) {
                    PasteButton(payloadType: String.self) { values in
                        guard available, !inProgress, let first = values.first else { return }
                        replace(first)
                    }
                } else {
                    // Read only on an explicit tap and only into the review draft.
                    Button("粘贴本机文字") {
                        guard available, !inProgress else { return }
                        guard let value = UIPasteboard.general.string else {
                            message = "本机剪贴板中没有文字"
                            return
                        }
                        replace(value)
                    }
                }
                #endif
                Button("读远端文字") {
                    if text.isEmpty { exchange(writing: false) } else { confirmRead = true }
                }
                .accessibilityIdentifier("clipboard.read")
                .confirmationDialog("用远端剪贴板文字替换草稿？", isPresented: $confirmRead) {
                    Button("读取并替换") { exchange(writing: false) }
                }
            }
            .disabled(inProgress || !available)
            TextEditor(text: $text)
                .frame(minHeight: 85, idealHeight: 105, maxHeight: 180)
                .autocorrectionDisabled().privacySensitive()
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(.secondary.opacity(0.35)))
                .disabled(inProgress)
                .accessibilityLabel("剪贴板文字草稿")
            if canStyle {
                HStack {
                    Text("整段格式").font(.caption)
                    styleButton("粗体", icon: "bold", bit: 1)
                    styleButton("斜体", icon: "italic", bit: 2)
                    styleButton("下划线", icon: "underline", bit: 4)
                }
                .disabled(inProgress)
            }
            Text("\(text.utf8.count) / 16384 字节 · " + (canStyle ? "支持三种文字样式" : "对端仅支持纯文字"))
                .font(.caption).foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 8) {
                Button("写入远端剪贴板") { exchange(writing: true) }
                    .buttonStyle(.borderedProminent).accessibilityIdentifier("clipboard.write")
                Button("复制纯文字到本机") {
                    guard available else { return }
                    do {
                        try DeviceClipboard.write(PCClipboardValue(text: text))
                        message = "已复制纯文字到本机"
                    } catch { message = error.localizedDescription }
                }
            }
            .disabled(!available || inProgress || text.isEmpty || text.utf8.count > 16384)
            if inProgress {
                HStack {
                    ProgressView().controlSize(.small)
                    Button("取消") { cancel() }
                }
            }
            if !message.isEmpty {
                Text(message).font(.callout).fixedSize(horizontal: false, vertical: true)
            }
        }
        .onChange(of: available) { if !$0 { clear() } }
        .onDisappear { clear() }
    }

    private func styleButton(_ title: String, icon: String, bit: Int) -> some View {
        Button { style ^= bit } label: { Image(systemName: icon).frame(width: 25, height: 22) }
            .tint(style & bit != 0 ? Color.accentColor : Color.secondary)
            .accessibilityLabel(Text(verbatim: title))
            .accessibilityValue(style & bit != 0 ? "已选" : "未选")
    }

    private func replace(_ value: String) {
        guard available, !inProgress else { return }
        do {
            text = try PCClipboardValue(text: value).text
            style = 0
            message = "已读入草稿，请核对后操作"
        } catch { message = error.localizedDescription }
    }

    private func exchange(writing: Bool) {
        guard available, !inProgress else { return }
        let id = UUID()
        attempt = id
        message = ""
        operation = Task { @MainActor in
            defer { if id == attempt { operation = nil; attempt = nil } }
            do {
                try Task.checkCancellation()
                let channel = try remote.clipboard(token: token)
                if writing {
                    let runs: [PCClipboardValue.Run] = style == 0 ? [] : [.init(start: 0, length: text.utf16.count, style: style)]
                    try await channel.send(PCClipboardValue(text: text, runs: runs))
                    guard id == attempt, available else { return }
                    #if os(macOS)
                    message = "远端已写入。关闭面板后可用「键盘 → 远端粘贴」"
                    #else
                    message = "远端已写入。关闭面板后可用「快捷键 → 远端粘贴」"
                    #endif
                } else {
                    let received = try await channel.fetchText()
                    guard id == attempt, available else { return }
                    text = received
                    style = 0
                    message = "已读入草稿，未改写本机剪贴板"
                }
            } catch let error as PCClipboardError {
                if id == attempt { message = error.localizedDescription }
            } catch {
                if id == attempt { message = "剪贴板访问已停止，请核实目标和授权" }
            }
        }
    }

    private func cancel() {
        operation?.cancel()
        attempt = nil
        operation = nil
        message = "已取消等待。若已请求写入，请核对远端结果"
    }

    private func clear() {
        cancel()
        text = ""
        style = 0
        message = ""
    }
}
