import OfficeDisplayCore
import SwiftUI

@main
struct LANRemotePreviewApp: App {
    var body: some Scene {
        WindowGroup { CalibrationPreview() }
    }
}

private struct CalibrationPreview: View {
    @State private var step = 0
    private let targets = [(x: 960, y: 540), (x: 0, y: 0), (x: 1919, y: 1079)]
    private let labels = ["中心", "左上角", "右下角"]

    var body: some View {
        VStack(spacing: 0) {
            #if os(macOS)
            Text("离线预览 · 如需合成联调，请打开 HandyMac，点击首页右上角的「合成联调」。")
                .font(.callout).padding()
            #endif
            OfficeDisplaySurface(width: 1920, height: 1080, cursor: targets[step]) {
                ZStack {
                    Color(red: 0.09, green: 0.22, blue: 0.27)
                    Rectangle().strokeBorder(.teal.opacity(0.8), lineWidth: 2)
                    Text("1920 × 1080 · 合成画面").foregroundStyle(.white)
                }
            }
            Button("预览校准 · \(labels[step])") {
                step = (step + 1) % targets.count
            }
            .padding()
        }
    }
}
