import AVFoundation
import Foundation
import OfficeDisplayCore
import SwiftUI

// Only a bounded mono buffer crosses the audio callback boundary. No temp file,
// saved recording or remote microphone stream is created.
private final class MicrophoneBuffer: @unchecked Sendable {
    let rate: Double
    private let lock = NSLock()
    private let limit: Int
    private var accepting = true
    private var samples = [Float]()

    init(rate: Double) {
        self.rate = rate
        limit = Int(rate * 25)
        samples.reserveCapacity(limit)
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        guard buffer.format.sampleRate == rate, let channels = buffer.floatChannelData else { return }
        lock.lock()
        defer { lock.unlock() }
        guard accepting else { return }
        let count = min(limit - samples.count, Int(buffer.frameLength))
        if count > 0 { samples.append(contentsOf: UnsafeBufferPointer(start: channels[0], count: count)) }
    }

    func take() -> [Float] {
        lock.lock()
        defer { lock.unlock() }
        accepting = false
        let result = samples
        samples = []
        return result
    }
}

private actor VoiceWorker {
    static let shared = VoiceWorker()
    func run(_ buffer: [Float], at rate: Double, script: OfflineSpeech.ChineseScript) throws -> String {
        try Task.checkCancellation()
        return try script.convert(OfflineSpeech.transcribe(buffer, rate: rate))
    }
}

@MainActor
private final class ActionVoiceRecorder: ObservableObject {
    private static weak var current: ActionVoiceRecorder?
    private var engine: AVAudioEngine?
    private var buffer: MicrophoneBuffer?
    private var deadline: Task<Void, Never>?
    private var inference: Task<Void, Never>?
    private var generation = UUID()
    @Published private(set) var recording = false
    @Published private(set) var decoding = false
    @Published private(set) var remaining = 25
    @Published private(set) var hint = "点开始录音，最多 25 秒。识别后可修改文字。"
    @Published var draft = ""
    @Published var script = OfflineSpeech.ChineseScript.original

    func begin() {
        guard OfflineSpeech.available, !recording, !decoding else { return }
        guard Self.current == nil else { hint = "另一窗口正在使用麦克风"; return }
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .notDetermined:
            hint = "授权后再点一次开始录音"
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
            return
        case .authorized: break
        default: hint = "请在系统隐私设置中允许 Handy 使用麦克风"; return
        }
        let marker = UUID()
        generation = marker
        Self.current = self
        do {
            #if os(iOS)
            let audio = AVAudioSession.sharedInstance()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true)
            #endif
            let recorder = AVAudioEngine()
            let node = recorder.inputNode
            let format = node.outputFormat(forBus: 0)
            guard format.channelCount > 0, format.commonFormat == .pcmFormatFloat32,
                  !format.isInterleaved, format.sampleRate.isFinite,
                  (8000...192000).contains(format.sampleRate),
                  node.inputFormat(forBus: 0).sampleRate > 0 else { throw OfflineSpeech.Failure.invalidAudio }
            let storage = MicrophoneBuffer(rate: format.sampleRate)
            buffer = storage
            node.installTap(onBus: 0, bufferSize: 2048, format: format) { audio, _ in
                storage.append(audio)
            }
            engine = recorder
            recorder.prepare()
            try recorder.start()
            recording = true
            remaining = 25
            hint = "正在本机录音，点结束即可识别"
            deadline = Task { @MainActor [weak self] in
                for second in (0..<25).reversed() {
                    do { try await Task.sleep(nanoseconds: 1_000_000_000) } catch { return }
                    guard let self, self.generation == marker, self.recording else { return }
                    self.remaining = second
                    if second == 0 { self.finish() }
                }
            }
        } catch {
            cancel()
            hint = "麦克风未就绪，请检查输入设备和权限"
        }
    }

    private func stopCapture() {
        deadline?.cancel()
        deadline = nil
        if let engine {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
        }
        engine = nil
        recording = false
        if Self.current === self {
            Self.current = nil
            #if os(iOS)
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            #endif
        }
    }

    func finish() {
        guard recording, let captured = buffer else { return }
        stopCapture()
        let samples = captured.take()
        let rate = captured.rate
        buffer = nil
        decoding = true
        hint = "本机识别中…"
        let marker = generation
        let script = self.script
        inference = Task(priority: .utility) { @MainActor [weak self] in
            do {
                let result = try await VoiceWorker.shared.run(samples, at: rate, script: script)
                guard let self, marker == self.generation, !Task.isCancelled else { return }
                self.draft += (self.draft.isEmpty ? "" : "\n") + result
                self.hint = "请核对文字，确认后才会发送"
            } catch {
                guard let self, marker == self.generation, !Task.isCancelled else { return }
                self.hint = "没有识别到清晰语音，请重试或直接编辑"
            }
            self?.decoding = false
            self?.inference = nil
        }
    }

    func cancel() {
        generation = UUID()
        stopCapture()
        _ = buffer?.take()
        buffer = nil
        inference?.cancel()
        inference = nil
        decoding = false
        hint = "录音与识别已停止"
    }
}

@MainActor
struct RemoteActions: View {
    @ObservedObject var remote: Remote
    let token: UUID
    let onClose: (() -> Void)?
    @AppStorage("handy.recipes.v1") private var encoded = Data()
    @StateObject private var voice = ActionVoiceRecorder()
    @State var page = RemoteActionPage.recipes
    var editingOnly = false
    @Environment(\.dynamicTypeSize) private var type
    @State private var title = "保存"
    @State private var macro = "key CTRL+S"
    @State private var note = ""
    @State private var playback: Task<Void, Never>?
    @State private var confirmsDelete = false
    @State private var editingButton = false
    @Environment(\.colorScheme) private var scheme

    private var valid: Bool { !editingOnly && remote.canInput && remote.actionToken == token }
    private var saved: [ActionRecipe] {
        guard !encoded.isEmpty else { return ActionRecipe.examples }
        return (try? JSONDecoder().decode([ActionRecipe].self, from: encoded)) ?? ActionRecipe.examples
    }
    private var current: ActionRecipe {
        ActionRecipe(label: title.trimmingCharacters(in: .whitespacesAndNewlines), macro: macro)
    }

    var body: some View {
        Group {
            if editingOnly {
                #if os(iOS)
                GeometryReader { area in
                    let plan = TabletHomeLayout(area.size, largeType: type > .xLarge,
                                                bottomInset: area.safeAreaInsets.bottom)
                    HStack(spacing: 0) {
                        if let plan { recipeRail(width: plan.railWidth) }
                        ScrollView {
                            editor(wide: plan != nil).padding(plan?.margin ?? 20)
                                .controlSize(plan == nil ? .regular : .large)
                        }
                    }
                }
                #else
                ScrollView { editor(wide: false).padding(20) }
                #endif
            } else { editor(wide: false) }
        }
        .buttonStyle(.bordered)
        .onChange(of: remote.canExchangeClipboard) { available in
            if !available && page == .clipboard { page = .recipes }
        }
        .onDisappear { stop(); voice.draft = "" }
        .onChange(of: valid) { active in if !active { stop(); voice.draft = "" } }
    }

    private func editor(wide: Bool) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                VStack(alignment: .leading) {
                    Text(onClose == nil ? "组合操作" : "快捷操作").font(wide ? .title2.bold() : .headline)
                    if editingOnly {
                        Text("连接后可在桌面执行组合").font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text(verbatim: remote.deviceLabel()).font(.caption).foregroundStyle(.secondary)
                            .lineLimit(1).truncationMode(.middle).privacySensitive()
                    }
                }
                Spacer()
                if editingOnly {
                    Button { editingButton = true } label: {
                        Label("快捷键设置", systemImage: "keyboard")
                            .fixedSize(horizontal: true, vertical: false).frame(minHeight: 32)
                    }
                    .accessibilityIdentifier("settings.keyButtons")
                    .sheet(isPresented: $editingButton) { ShortcutButtonEditor() }
                }
                if let onClose {
                    Button("关闭") { stop(); onClose() }.frame(minHeight: wide ? 44 : nil)
                }
            }
            if !editingOnly {
                Picker("操作类型", selection: $page) {
                    Text("组合").tag(RemoteActionPage.recipes)
                    Text("语音输入").tag(RemoteActionPage.voice)
                    if remote.canExchangeClipboard { Text("剪贴板").tag(RemoteActionPage.clipboard) }
                }
                .pickerStyle(.segmented)
                .onChange(of: page) { _ in
                    if playback != nil || voice.recording || voice.decoding { stop() }
                    note = ""
                }
            }
            if editingOnly || page == .recipes { recipes(wide: wide) }
            else if page == .voice { dictation }
            else if remote.canExchangeClipboard {
                ClipboardPanel(remote: remote, token: token)
            }
            if !note.isEmpty {
                Text(note).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    #if os(iOS)
    private func recipeRail(width: CGFloat) -> some View {
        let palette = HandyPalette(scheme: scheme)
        return VStack(alignment: .leading, spacing: 12) {
            Label("我的组合", systemImage: "command").font(.headline)
                .padding(.horizontal, 10).frame(minHeight: 44)
            Button { title = ""; macro = ""; note = "" } label: {
                Label("新建组合", systemImage: "plus")
                    .padding(.horizontal, 10)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .foregroundStyle(palette.accent).measuredForLayoutCheck("recipeAdd")
            Divider()
            ScrollView {
                VStack(spacing: 6) {
                    ForEach(saved) { item in
                        let active = title == item.label
                        Button { title = item.label; macro = item.macro; note = "" } label: {
                            Text(verbatim: item.label).lineLimit(2).truncationMode(.middle)
                                .foregroundStyle(active ? palette.accent : palette.ink)
                                .padding(.horizontal, 10).padding(.vertical, 6)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .background(active ? palette.tint : .clear, in: RoundedRectangle(cornerRadius: 9))
                                .contentShape(Rectangle()).privacySensitive()
                        }
                        .accessibilityAddTraits(active ? .isSelected : [])
                    }
                }
            }
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 12).padding(.vertical, 20)
        .frame(width: width).frame(maxHeight: .infinity)
        .background(palette.rail)
        .measuredForLayoutCheck("recipeRail")
    }
    #endif

    private func recipes(wide: Bool) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if !wide {
                ScrollView(.horizontal, showsIndicators: true) {
                    HStack {
                        ForEach(saved) { item in
                            Button(item.label) { title = item.label; macro = item.macro; note = "" }
                                .tint(item.label == title ? HandyPalette(scheme: scheme).accent : Color.secondary)
                        }
                        Button("新建") { title = ""; macro = ""; note = "" }
                    }
                    .padding(.vertical, 4)
                }
            }
            TextField("名称", text: $title).textFieldStyle(.roundedBorder)
                .frame(minHeight: wide ? 44 : nil).measuredForLayoutCheck("recipeName")
            TextEditor(text: $macro)
                .font(.system(.body, design: .monospaced))
                .frame(minHeight: wide ? 198 : 94, idealHeight: wide ? 280 : 110)
                .measuredForLayoutCheck("recipeEditor")
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.secondary.opacity(0.45)))
                .autocorrectionDisabled()
            HStack {
                Button("＋按键") { append("按键 CTRL+S") }.disabled(!editingOnly && remote.mode == .text)
                Button("＋等待") { append("等待 200") }
                Button("＋文字") { append("文字 你好") }
            }
            Text(remote.features?.macOS == true ? "每行一步，CTRL 和 CMD 发送 ⌘，CONTROL 发送 Control。组合保存在本机，避免保存密码。" :
                    "每行一步，等待时间以毫秒计。组合保存在本机，避免保存密码。")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("保存") { save() }
                Button("删除", role: .destructive) { confirmsDelete = true }
                    .disabled(!saved.contains { $0.label == current.label })
            }
            .confirmationDialog("删除这个组合？", isPresented: $confirmsDelete) {
                Button("删除", role: .destructive) { erase() }
            }
        }
        .disabled(playback != nil)
        .overlay(alignment: .bottomTrailing) {
            if editingOnly {
                EmptyView()
            } else if playback == nil {
                Button("执行") { execute() }.buttonStyle(.borderedProminent).disabled(!valid)
                    .measuredForLayoutCheck("recipeExecute")
            } else {
                Button("停止") { playback?.cancel(); playback = nil; note = "已取消后续步骤" }
            }
        }
    }

    private var dictation: some View {
        VStack(alignment: .leading, spacing: 10) {
            if OfflineSpeech.available {
                Text("Whisper Base · 本机识别").font(.subheadline.bold())
                Picker("中文输出", selection: $voice.script) {
                    ForEach(OfflineSpeech.ChineseScript.allCases, id: \.self) { choice in
                        Text(choice.rawValue).tag(choice)
                    }
                }
                .pickerStyle(.segmented)
                .disabled(voice.recording || voice.decoding)
                .accessibilityHint("仅影响下一次录音")
                Text(voice.hint).font(.callout).foregroundStyle(.secondary)
                HStack {
                    if voice.recording {
                        Button("结束并识别 · \(voice.remaining) 秒") { voice.finish() }
                    } else if voice.decoding {
                        ProgressView().controlSize(.small)
                    } else {
                        Button("开始录音") { note = ""; voice.begin() }.disabled(!valid)
                    }
                    if voice.recording || voice.decoding {
                        Button("取消") { voice.cancel() }
                    }
                }
            } else {
                Text("轻量版未包含离线模型，可使用系统键盘听写或安装语音版。")
                    .font(.callout).foregroundStyle(.secondary)
            }
            TextEditor(text: $voice.draft).frame(minHeight: 120).privacySensitive()
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.secondary.opacity(0.45)))
                .accessibilityLabel("待确认文字")
            HStack {
                Button("清空") { voice.cancel(); voice.draft = ""; note = "" }
                Spacer()
                Button("确认发送") { sendDraft() }.buttonStyle(.borderedProminent)
                    .disabled(!valid || voice.recording || voice.decoding ||
                              voice.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
    }

    private func append(_ step: String) {
        macro += (macro.isEmpty || macro.hasSuffix("\n") ? "" : "\n") + step
    }

    private func save() {
        do {
            _ = try current.steps(mac: remote.features?.macOS == true)
            let updated = try current.storing(in: saved)
            encoded = try JSONEncoder().encode(updated)
            title = current.label
            note = "已保存在本机"
        } catch { note = error.localizedDescription }
    }

    private func erase() {
        do {
            encoded = try JSONEncoder().encode(saved.filter { $0.label != current.label })
            title = ""
            macro = ""
            note = "已删除"
        } catch { note = "删除失败" }
    }

    private func sendDraft() {
        guard valid, !voice.recording, !voice.decoding,
              !voice.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let input: PCInput
        do { input = try ActionRecipe.textInput(voice.draft, textOnly: remote.mode == .text) }
        catch { note = error.localizedDescription; return }
        guard remote.sendActions([input], token: token) else {
            note = "未发送，请检查窗口焦点、连接或文字内容"
            return
        }
        voice.draft = ""
        note = "已提交到当前连接"
    }

    private func execute() {
        guard valid, playback == nil else { return }
        do {
            let steps = try current.steps(mac: remote.features?.macOS == true, textOnly: remote.mode == .text,
                                          legacyMacKeyboard: remote.features?.legacyMacKeyboard == true)
            playback = Task { @MainActor in
                for (index, step) in steps.enumerated() {
                    guard !Task.isCancelled else { return }
                    guard valid else { playback = nil; note = "连接已变化，操作停止"; return }
                    note = "执行第 \(index + 1) / \(steps.count) 步"
                    let delay: Int
                    switch step {
                    case .input(let events):
                        guard remote.sendActions(events, token: token) else {
                            note = "无法提交，已取消后续步骤"; playback = nil; return
                        }
                        delay = 32
                    case .wait(let ms):
                        delay = ms
                    }
                    do { try await Task.sleep(nanoseconds: UInt64(delay) * 1_000_000) } catch { return }
                }
                guard !Task.isCancelled else { return }
                playback = nil
                note = "已提交 \(steps.count) 步"
            }
        } catch { note = error.localizedDescription }
    }

    private func stop() {
        playback?.cancel()
        playback = nil
        voice.cancel()
    }
}
