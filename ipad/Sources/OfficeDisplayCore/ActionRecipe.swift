import Foundation

/// Local, opt-in shortcuts. No files, scripts or commands are accepted from a peer.
public struct ActionRecipe: Codable, Equatable, Identifiable {
    public let label: String
    public let macro: String
    public var id: String { label }

    public init(label: String, macro: String) {
        self.label = label
        self.macro = macro
    }

    public static let examples = [
        ActionRecipe(label: "保存", macro: "key CTRL+S"),
        ActionRecipe(label: "撤销", macro: "key CTRL+Z"),
        ActionRecipe(label: "全选复制", macro: "key CTRL+A\nwait 100\nkey CTRL+C"),
        ActionRecipe(label: "查找", macro: "key CTRL+F"),
        ActionRecipe(label: "命令面板", macro: "key CTRL+SHIFT+P"),
        ActionRecipe(label: "选中当前行", macro: "key HOME\nkey SHIFT+END")
    ]

    public enum Step: Equatable {
        case input([PCInput])
        case wait(Int)
    }

    public enum Failure: Error, LocalizedError {
        case invalidKey, duplicateKey, invalidName, tooLong, invalidLine(Int), tooMany, textOnly, unsupportedInsert
        case invalidText, textTooLong, largePacket(Int?), unsupportedPosition
        public var errorDescription: String? {
            switch self {
            case .invalidKey: return "请检查键名，修饰键在前，最多五个键"
            case .duplicateKey: return "映射后的按键不能重复，请检查目标设备的修饰键设置"
            case .invalidName: return "请填写不超过 40 个字的名称"
            case .tooLong: return "每组最多 100 步、累计等待 60 秒，文字合计 16 KiB"
            case .invalidLine(let line): return "请检查第 \(line) 行的按键、文字或等待毫秒数"
            case .tooMany: return "最多保存 48 组操作"
            case .textOnly: return "纯文字模式不接受按键，请切换到控制模式"
            case .unsupportedInsert: return "此接收端尚未支持 Insert / Help"
            case .unsupportedPosition: return "当前连接不支持此键，请使用新版 Mac 的显示与控制模式或改用其他按键"
            case .invalidText: return "文字为空或包含不支持的控制字符"
            case .textTooLong: return "文字超过 16 KiB，请分段发送"
            case .largePacket(let line):
                if let line { return "第 \(line) 行文字编码后超过 32 KiB，请拆成多个文字步骤" }
                return "文字编码后超过 32 KiB，请分段发送"
            }
        }
    }

    // Preserve destination-specific labels in saved shortcuts. In particular
    // a Mac F13 button must not turn into a screenshot on a Windows peer.
    private static let macOnly = ["HELP":0x1d2, "CLEAR":0x1c5, "F13":44, "F14":0x146, "F15":19]
    private static let keys: [String:Int] = {
        var all = ["SHIFT":16,"CTRL":17,"CONTROL":17,"ALT":18,"OPTION":18,
                   "META":91,"WIN":91,"CMD":91,"COMMAND":91,
                   "LEFT":37,"UP":38,"RIGHT":39,"DOWN":40,"ENTER":13,"ESC":27,
                   "TAB":9,"SPACE":32,"BACKSPACE":8,"DELETE":46,"HOME":36,"END":35,
                   "PAGEUP":33,"PAGEDOWN":34,"INSERT":45,
                   "RCTRL":0x19d, "RSHIFT":0x136, "RALT":0x1b8, "ROPTION":0x1b8, "RWIN":92, "RCMD":92,
                   "GRAVE":0x129, "MINUS":0x10c, "EQUAL":0x10d, "LBRACKET":0x11a, "RBRACKET":0x11b,
                   "BACKSLASH":0x12b, "SEMICOLON":0x127, "QUOTE":0x128, "COMMA":0x133,
                   "DOT":0x134, "SLASH":0x135, "CAPSLOCK":0x13a, "MENU":0x1dd, "SCROLLLOCK":0x146,
                   "PAUSE":19, "PRINTSCREEN":44, "NUMLOCK":0x1c5, "NUMENTER":0x19c, "NUMDIV":0x1b5,
                   "NUMMUL":0x137, "NUMMINUS":0x14a, "NUMPLUS":0x14e, "NUMDOT":0x153]
        for (index, code) in [0x152, 0x14f, 0x150, 0x151, 0x14b, 0x14c, 0x14d, 0x147, 0x148, 0x149].enumerated() {
            all["NUM\(index)"] = code
        }
        for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" {
            all[String(char)] = char.asciiValue.map(Int.init)
        }
        for i in 1...12 { all["F\(i)"] = 111 + i }
        return all
    }()

    /// Validate edited dictation before clearing the local draft or scheduling any input.
    public static func textInput(_ value: String, textOnly: Bool) throws -> PCInput {
        try textInput(value, textOnly: textOnly, line: nil)
    }

    private static func textInput(_ value: String, textOnly: Bool, line: Int?) throws -> PCInput {
        guard value.utf8.count <= 16384 else { throw Failure.textTooLong }
        guard !value.isEmpty, value.unicodeScalars.allSatisfy({
            ($0.value >= 32 && !(127...159).contains($0.value)) || [9,10,13].contains($0.value)
        }) else {
            if let line { throw Failure.invalidLine(line) }
            throw Failure.invalidText
        }
        let event = PCInput.text(value)
        // Foundation may escape quotes, slashes and tabs. Validate using the exact
        // sender before returning a single step or accepting a dictation draft.
        do { _ = try event.packet(textOnly ? .text : .desktop) }
        catch { throw Failure.largePacket(line) }
        return event
    }

    public func steps(mac: Bool, textOnly: Bool = false, legacyMacKeyboard: Bool = false) throws -> [Step] {
        guard macro.utf16.count <= 65536 else { throw Failure.tooLong }
        var steps = [Step]()
        var wait = 0
        var bytes = 0
        let lines = macro.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n")
        for (index, line) in lines.enumerated() {
            if line.trimmingCharacters(in: .whitespaces).isEmpty { continue }
            guard let space = line.firstIndex(of: " "), !line.contains("\r") else { throw Failure.invalidLine(index+1) }
            let value = String(line[line.index(after: space)...])
            guard !value.isEmpty else { throw Failure.invalidLine(index+1) }
            switch line[..<space].lowercased() {
            case "key", "按键":
                guard !textOnly else { throw Failure.textOnly }
                let parts = value.trimmingCharacters(in: .whitespaces).uppercased().components(separatedBy: "+")
                guard (1...5).contains(parts.count) else { throw Failure.invalidKey }
                let codes = try parts.map { part -> Int in
                    guard let code = Self.keys[part] ?? (mac ? Self.macOnly[part] : nil)
                    else { throw Failure.invalidKey }
                    // CTRL follows the target. CONTROL is a literal Control even on macOS.
                    let wire = mac && part == "CTRL" ? 91 : code
                    guard !mac || PCKeys.macKey(wire) != nil else { throw Failure.invalidKey }
                    if mac && legacyMacKeyboard && !PCKeys.legacyMacSupports(wire) {
                        throw wire == 45 ? Failure.unsupportedInsert : Failure.unsupportedPosition
                    }
                    return wire
                }
                guard Set(codes).count == codes.count else { throw Failure.duplicateKey }
                guard codes.dropLast().allSatisfy({ code in
                    guard let key = PCKeys.macKey(code) else { return false }
                    return PCKeyLayout.modifiers.contains(key)
                }) else { throw Failure.invalidKey }
                steps.append(.input(PCKeys.chord(codes)))
            case "wait", "等待":
                guard (1...5).contains(value.utf8.count), value.utf8.allSatisfy({ (48...57).contains($0) }),
                      let ms = Int(value) else { throw Failure.invalidLine(index+1) }
                wait += ms
                steps.append(.wait(ms))
            case "text", "文字":
                bytes += value.utf8.count
                guard bytes <= 16384 else { throw Failure.tooLong }
                let event = try Self.textInput(value, textOnly: textOnly, line: index+1)
                steps.append(.input([event]))
            default: throw Failure.invalidLine(index+1)
            }
            guard steps.count <= 100, wait <= 60000, bytes <= 16384 else { throw Failure.tooLong }
        }
        guard !steps.isEmpty else { throw Failure.invalidLine(1) }
        return steps
    }

    public func storing(in current: [ActionRecipe]) throws -> [ActionRecipe] {
        guard !label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, label.utf16.count <= 40,
              !label.unicodeScalars.contains(where: { $0.value < 32 }) else { throw Failure.invalidName }
        // Favorites are shared across targets. Validate the whole recipe with
        // a single mapping, including CTRL as Command on a Mac.
        do { _ = try steps(mac: false) }
        catch Failure.duplicateKey { _ = try steps(mac: true) }
        catch Failure.invalidKey { _ = try steps(mac: true) }
        var revised = current
        if let index = revised.firstIndex(where: { $0.label == label }) {
            revised[index] = self
        } else {
            guard revised.count < 48 else { throw Failure.tooMany }
            revised.append(self)
        }
        return revised
    }
}
