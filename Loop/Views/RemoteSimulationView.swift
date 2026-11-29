import Foundation
import SwiftUI

struct RemoteSimulationView: View {
    @State private var endpoint = ""
    @State private var token = ""
    @State private var watchID = ""
    @State private var lookupID = ""
    @StateObject private var model = RemoteSimulationModel()

    var body: some View {
        Form {
            Section {
                Text("仅发送模拟探针。手表在应用内模拟执行并回传结果。")
            }

            Section("台架连接") {
                TextField("HTTPS 服务器地址", text: $endpoint)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                SecureField("台架控制令牌", text: $token)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                TextField("手表设备 ID", text: $watchID)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            .disabled(model.probeID != nil || model.busy)

            if let probeID = model.probeID {
                Section("请求状态") {
                    Text(model.message)
                    Text(probeID)
                        .font(.footnote.monospaced())
                        .textSelection(.enabled)

                    Button("刷新状态") {
                        Task { await model.refresh() }
                    }
                    if model.canRetrySubmission {
                        Button("重试同一探针") {
                            Task { await model.retrySubmission() }
                        }
                    }
                    if model.canReset {
                        Button("清除本次查询") {
                            model.reset()
                            lookupID = ""
                        }
                    }
                }
                .disabled(model.busy)
            } else {
                Section("模拟探针") {
                    Button("发送测试探针") {
                        Task { await model.start(endpoint: endpoint, token: token, watchID: watchID) }
                    }
                    TextField("已有探针 ID", text: $lookupID)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("查询已有探针") {
                        Task { await model.lookup(endpoint: endpoint, token: token, probeID: lookupID) }
                    }
                    if !model.message.isEmpty {
                        Text(model.message)
                    }
                }
                .disabled(model.busy)
            }
        }
        .navigationTitle("远程台架测试")
        .task(id: model.probeID) {
            while model.shouldPoll {
                do {
                    try await Task.sleep(for: .seconds(3))
                } catch {
                    return
                }
                if model.shouldPoll {
                    await model.refresh()
                }
            }
        }
    }
}

@MainActor
private final class RemoteSimulationModel: ObservableObject {
    @Published private(set) var probeID: String?
    @Published private(set) var message = ""
    @Published private(set) var busy = false
    @Published private(set) var canRetrySubmission = false
    @Published private var state: ProbeState?
    @Published private var missing = false

    private let client = SimulationClient()
    private var connection: Connection?
    private var submission: ProbeSubmission?

    var canReset: Bool { state?.isTerminal == true || (missing && submission == nil) }
    var shouldPoll: Bool { probeID != nil && !canReset }

    func start(endpoint: String, token: String, watchID: String) async {
        guard !busy, probeID == nil else { return }
        guard let connection = Connection(endpoint: endpoint, token: token),
              Self.isIdentifier(watchID) else {
            message = "请输入有效的 HTTPS 地址、台架控制令牌和手表设备 ID。"
            return
        }
        self.connection = connection
        let submission = ProbeSubmission(probeID: UUID().uuidString.lowercased(), watchID: watchID)
        self.submission = submission
        probeID = submission.probeID
        await retrySubmission()
    }

    func lookup(endpoint: String, token: String, probeID: String) async {
        guard !busy, self.probeID == nil else { return }
        guard let connection = Connection(endpoint: endpoint, token: token),
              Self.isIdentifier(probeID) else {
            message = "请输入有效的 HTTPS 地址、台架控制令牌和探针 ID。"
            return
        }
        self.connection = connection
        self.probeID = probeID
        await refresh()
    }

    func retrySubmission() async {
        guard !busy, let connection, let submission else { return }
        busy = true
        canRetrySubmission = false
        message = "正在发送测试探针…"
        defer { busy = false }
        do {
            apply(try await client.submit(submission, connection: connection))
        } catch {
            message = "服务器接收结果未知。可查询状态，或用同一个 ID 重试。"
            canRetrySubmission = true
        }
    }

    func refresh() async {
        guard !busy, let connection, let probeID else { return }
        busy = true
        defer { busy = false }
        do {
            apply(try await client.status(probeID, connection: connection))
        } catch SimulationError.notFound {
            missing = true
            canRetrySubmission = submission != nil
            message = "服务器暂未找到此探针。"
        } catch is CancellationError {
            return
        } catch {
            if let state {
                message = "未能刷新。上次状态：\(state.title)"
            } else {
                message = "未能核对探针状态。"
            }
        }
    }

    func reset() {
        guard !busy, canReset else { return }
        probeID = nil
        submission = nil
        connection = nil
        state = nil
        missing = false
        canRetrySubmission = false
        message = ""
    }

    private func apply(_ status: ProbeStatus) {
        state = status.state
        missing = false
        canRetrySubmission = false
        message = status.state.title
    }

    private static func isIdentifier(_ value: String) -> Bool {
        value != "." && value != ".." && value.range(of: #"^[A-Za-z0-9_.:-]{1,128}$"#, options: .regularExpression) != nil
    }
}

private struct Connection {
    let baseURL: URL
    let token: String

    init?(endpoint: String, token: String) {
        guard let components = URLComponents(string: endpoint.trimmingCharacters(in: .whitespacesAndNewlines)),
              components.scheme == "https", let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil,
              components.query == nil, components.fragment == nil,
              let url = components.url,
              token.utf8.count >= 32,
              token.utf8.allSatisfy({ (33...126).contains($0) }) else { return nil }
        baseURL = url
        self.token = token
    }
}

private struct ProbeSubmission: Encodable {
    let probeID: String
    let watchID: String

    enum CodingKeys: String, CodingKey {
        case probeID = "probe_id"
        case watchID = "watch_id"
    }
}

private struct ProbeStatus: Decodable {
    let state: ProbeState
}

private enum ProbeState: String, Decodable {
    case pending, delivered, confirmed, expired, unknown

    var isTerminal: Bool {
        switch self {
        case .confirmed, .expired, .unknown: return true
        case .pending, .delivered: return false
        }
    }

    var title: String {
        switch self {
        case .pending: return "服务器已收到，等待手表"
        case .delivered: return "手表已收到，等待模拟确认"
        case .confirmed: return "模拟泵已确认"
        case .expired: return "探针已过期，手表未确认接收"
        case .unknown: return "探针已过期，模拟执行结果未知"
        }
    }
}

private enum SimulationError: Error {
    case notFound, badResponse
}

private final class SimulationClient: NSObject, URLSessionTaskDelegate {
    func submit(_ submission: ProbeSubmission, connection: Connection) async throws -> ProbeStatus {
        try await request(connection: connection, body: JSONEncoder().encode(submission))
    }

    func status(_ probeID: String, connection: Connection) async throws -> ProbeStatus {
        try await request(connection: connection, probeID: probeID)
    }

    private func request(connection: Connection, probeID: String? = nil, body: Data? = nil) async throws -> ProbeStatus {
        var url = connection.baseURL
            .appendingPathComponent("v1")
            .appendingPathComponent("sim")
            .appendingPathComponent("probes")
        if let probeID {
            url.appendPathComponent(probeID)
        }
        var request = URLRequest(url: url, timeoutInterval: 8)
        request.setValue("Bearer \(connection.token)", forHTTPHeaderField: "Authorization")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = body
        }
        let (data, response) = try await URLSession.shared.data(for: request, delegate: self)
        guard let response = response as? HTTPURLResponse else { throw SimulationError.badResponse }
        if response.statusCode == 404 { throw SimulationError.notFound }
        guard (200..<300).contains(response.statusCode) else { throw SimulationError.badResponse }
        return try JSONDecoder().decode(ProbeStatus.self, from: data)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
