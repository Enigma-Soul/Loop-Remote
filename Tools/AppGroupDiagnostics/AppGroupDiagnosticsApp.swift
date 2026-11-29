import Foundation
import SwiftUI

@main
struct AppGroupDiagnosticsApp: App {
    var body: some Scene {
        WindowGroup {
            NavigationStack {
                DiagnosticsView()
            }
        }
    }
}

private struct DiagnosticsView: View {
    @State private var groupID = "group.com.enigmasoul.loopremoteGroup"
    @State private var results: [String] = []

    var body: some View {
        Form {
            Section("待检查的共享容器") {
                TextField("App Group ID", text: $groupID)
                    .font(.footnote.monospaced())
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                Button("运行读写检查", action: run)
            }

            if !results.isEmpty {
                Section("结果") {
                    Text(results.joined(separator: "\n"))
                        .textSelection(.enabled)
                }
            }
        }
        .navigationTitle("App Group 诊断")
    }

    private func run() {
        let files = FileManager.default
        let identifier = groupID.trimmingCharacters(in: .whitespacesAndNewlines)
        results = ["普通沙盒：\(checkWrite(in: files.temporaryDirectory))"]
        guard identifier.hasPrefix("group."), identifier.count > 6 else {
            results.append("共享容器：请输入有效的 App Group ID")
            return
        }
        results.append("App Group：\(identifier)")
        guard let container = files.containerURL(forSecurityApplicationGroupIdentifier: identifier) else {
            results.append("共享容器：系统未返回 URL")
            return
        }
        results.append("共享容器：系统返回了 URL")
        results.append("共享目录：\(checkWrite(in: container))")
    }

    private func checkWrite(in directory: URL) -> String {
        let files = FileManager.default
        let url = directory.appendingPathComponent("app-group-diagnostic-\(UUID().uuidString).tmp")
        let sample = Data("App Group diagnostic".utf8)
        var stage = "写入"
        do {
            try sample.write(to: url, options: .withoutOverwriting)
            stage = "读回"
            let matches = try Data(contentsOf: url) == sample
            stage = "清理"
            try files.removeItem(at: url)
            return matches ? "写入、读回和清理成功" : "读回内容不一致，临时文件已清理"
        } catch {
            if stage == "读回" {
                try? files.removeItem(at: url)
            }
            let error = error as NSError
            return "\(stage)失败（\(error.domain) \(error.code)）"
        }
    }
}
