import OfficeDisplayCore
import SwiftUI

/// A review never starts a transfer. The parent checks its listing token
/// again after this sheet and the system picker have both been dismissed.
struct FileReview: Identifiable {
    static func sizeLabel(_ value: Int64) -> String {
        if value < 1000 { return "\(value) B" }
        return ByteCountFormatter.string(fromByteCount: value, countStyle: .file)
    }

    enum Kind {
        case upload([URL])
        case download
        case results(FileTransferReport)
    }

    let id = UUID()
    let token: UUID
    let kind: Kind
}

struct FileReviewSheet: View {
    let review: FileReview
    @ObservedObject var model: FileBrowserModel
    let confirm: (FileReview) -> Void
    @Environment(\.dismiss) private var dismiss

    private var title: String {
        switch review.kind {
        case .upload: return "核对上传"
        case .download: return "核对下载"
        case .results: return "传输结果"
        }
    }

    var body: some View {
        HandyNavigation {
            List {
                switch review.kind {
                case .upload(let files):
                    Section {
                        Label(model.location.displayPath, systemImage: "folder")
                        Text("逐个上传，同名文件自动编号。出错或取消后停止。")
                            .foregroundStyle(.secondary)
                    } header: { Text("对方保存位置") }
                    Section {
                        ForEach(files.indices, id: \.self) { index in
                            let url = files[index]
                            detail(url.lastPathComponent, sub: url.deletingLastPathComponent().lastPathComponent)
                        }
                    } header: { Text("已选 \(files.count) 个文件") }
                case .download:
                    let selected = model.selection.items
                    Section {
                        ForEach(selected) { item in
                            HStack {
                                detail(item.entry.name, sub: item.location.displayPath + " · " +
                                       FileReview.sizeLabel(item.entry.size))
                                Spacer(minLength: 4)
                                Button { model.removeSelected(id: item.id) } label: {
                                    Image(systemName: "minus.circle").frame(minWidth: 44, minHeight: 44)
                                }
                                .buttonStyle(.borderless)
                                .accessibilityLabel("从清单移除 \(item.entry.name)")
                            }
                        }
                    } header: { Text("已选 \(selected.count) 个文件") } footer: {
                        Text("依次保存到同一个文件夹，同名文件自动编号。出错或取消后停止。")
                    }
                case .results(let report):
                    Section {
                        ForEach(report.rows) { row in
                            VStack(alignment: .leading, spacing: 5) {
                                detail(row.name, sub: row.path)
                                outcome(row.outcome).font(.callout)
                            }
                        }
                    } header: {
                        Text("\(report.uploading ? "上传" : "下载")完成 \(report.completed)/\(report.rows.count)")
                    }
                }
            }
            .navigationTitle(title)
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("关闭") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    switch review.kind {
                    case .upload:
                        Button("上传到这里") { confirm(review) }
                            .disabled(!model.canUpload || model.pickerToken != review.token)
                            .accessibilityIdentifier("files.confirmUploads")
                    case .download:
                        Button("选保存位置") { confirm(review) }
                            .disabled(model.selection.items.isEmpty || model.pickerToken != review.token)
                            .accessibilityIdentifier("files.confirmDownloads")
                    case .results: EmptyView()
                    }
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 460, minHeight: 360)
        #endif
    }

    private func detail(_ title: String, sub: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
            Text(sub).font(.caption).foregroundStyle(.secondary)
        }
        .textSelection(.enabled)
    }

    @ViewBuilder private func outcome(_ result: FileTransferReport.Outcome) -> some View {
        switch result {
        case .saved(let name): Label("已保存为 \(name)", systemImage: "checkmark.circle")
        case .unconfirmed: Label("回执未确认，请核对后再操作", systemImage: "exclamationmark.triangle")
        case .failed: Label("传输失败", systemImage: "xmark.circle")
        case .cancelled: Label("已取消", systemImage: "minus.circle")
        case .notStarted: Text("未开始").foregroundStyle(.secondary)
        }
    }
}
