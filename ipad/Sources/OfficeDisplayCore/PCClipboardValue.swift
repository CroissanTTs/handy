import Foundation

/// Plain text, or the small set of styles explicitly negotiated by both peers.
/// No serialized platform pasteboard objects, attachments, paths or URLs.
public struct PCClipboardValue: Equatable, Sendable, CustomStringConvertible, CustomDebugStringConvertible {
    public struct Run: Equatable, Sendable {
        public let start: Int
        public let length: Int
        public let style: Int

        public init(start: Int, length: Int, style: Int) {
            self.start = start
            self.length = length
            self.style = style
        }
    }

    public let text: String
    public let runs: [Run]
    public var description: String { "Handy 剪贴板文字" }
    public var debugDescription: String { description }

    public init(text: String, runs: [Run] = []) throws {
        guard !text.isEmpty, text.utf8.count <= 16_384, !text.utf8.contains(0), runs.count <= 128 else {
            throw PCClipboardError.content
        }
        let units = text as NSString
        func boundary(_ index: Int) -> Bool {
            index == units.length || !(0xdc00...0xdfff).contains(units.character(at: index))
        }
        var end = 0
        for run in runs {
            guard run.start >= end, run.start < units.length, run.length > 0,
                  run.length <= units.length - run.start, (1...7).contains(run.style),
                  boundary(run.start), boundary(run.start + run.length) else { throw PCClipboardError.content }
            end = run.start + run.length
        }
        self.text = text
        self.runs = runs
    }

    func packet(allowStyled: Bool) throws -> Data {
        var body: [String: Any] = ["type": "text", "text": text]
        if !runs.isEmpty {
            guard allowStyled else { throw PCClipboardError.unsupported }
            body["type"] = "styled"
            body["runs"] = runs.map { ["start": $0.start, "length": $0.length, "style": $0.style] }
        }
        do { return try OfficeWire.message(body) }
        catch OfficeWire.Failure.invalidLength { throw PCClipboardError.messageSize }
        catch { throw PCClipboardError.content }
    }

    static func decode(_ data: Data, allowStyled: Bool) throws -> Self {
        try decode(clipboardFields(data), allowStyled: allowStyled)
    }

    static func decode(_ body: [String: Any], allowStyled: Bool) throws -> Self {
        guard let text = body["text"] as? String, let type = body["type"] as? String else {
            throw PCClipboardError.content
        }
        if type == "text", body.count == 2 { return try Self(text: text) }
        guard type == "styled", allowStyled, body.count == 3, let entries = body["runs"] as? [[String: Any]],
              (1...128).contains(entries.count) else { throw PCClipboardError.content }
        let runs = try entries.map { entry -> Run in
            guard entry.count == 3, let start = clipboardInteger(entry["start"]),
                  let length = clipboardInteger(entry["length"]), let style = clipboardInteger(entry["style"])
            else { throw PCClipboardError.content }
            return Run(start: start, length: length, style: style)
        }
        return try Self(text: text, runs: runs)
    }
}

public enum PCClipboardError: Error, LocalizedError {
    case denied, content, messageSize, unsupported, unconfirmed, identity, disconnected, local

    public var errorDescription: String? {
        switch self {
        case .denied: return "此桌面未允许剪贴板，或授权已失效"
        case .content: return "请选择 16 KiB 以内的非空文字。文件请用文件传输"
        case .messageSize: return "换行或格式等编码后整条消息超过 32 KiB，请分段粘贴"
        case .unsupported: return "对端不支持此格式，未发送"
        case .unconfirmed: return "未收到写入回执，请先核对远端剪贴板，避免重复操作"
        case .identity: return "设备绑定或证书已变化，已停止剪贴板操作"
        case .disconnected: return "剪贴板连接已结束，请核对桌面连接"
        case .local: return "本机剪贴板不可用"
        }
    }
}

func clipboardInteger(_ field: Any?) -> Int? {
    guard let number = field as? NSNumber,
          ["s", "i", "l", "q"].contains(String(cString: number.objCType)) else { return nil }
    return Int(number.stringValue)
}

func clipboardFields(_ data: Data) throws -> [String: Any] {
    guard data.count <= 32_768, let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          object["type"] is String else { throw PCClipboardError.content }
    return object
}
