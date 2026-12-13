import Foundation
import Network

/// One user-initiated check of the temporary test endpoint. This client has no signing key,
/// application writes, retry path, device store or access to any desktop or file channel.
@MainActor
public final class PCHelloCheck {
    private let progress: (PCStep) -> Void
    private let completed: (String) -> Void
    private var link: NWConnection?
    private var timeout: Task<Void, Never>?
    private var started = false
    private var hasTCP = false
    private var fingerprint: String?
    private var step = PCStep.address

    public init(progress: @escaping (PCStep) -> Void, completed: @escaping (String) -> Void) {
        self.progress = progress
        self.completed = completed
    }

    public func start(host: String, port: UInt16 = OfficeWire.port) {
        guard !started else { return }
        started = true
        let destination: String
        switch PCDestination.parse(host) {
        case .success(let name): destination = name
        case .failure(let error): return completed(error.rawValue)
        }
        // Only an in-process loopback fixture can supply an ephemeral test port.
        guard port > 0, let endpoint = NWEndpoint.Port(rawValue: port),
              port == OfficeWire.port || destination == "127.0.0.1" else {
            return completed(PCDestination.Failure.port.rawValue)
        }
        // Use the same first-contact certificate policy as the temporary Windows flow.
        // The peer has not been authenticated by the user. Never save the fingerprint.
        let connection = PCTransport.client(host: destination, port: endpoint, pin: nil, pair: true,
                                             queue: .main, connected: { [weak self] in
            MainActor.assumeIsolated { self?.connected() }
        }, verified: { [weak self] value in
            MainActor.assumeIsolated {
                guard let self, self.link != nil else { return }
                self.connected()
                self.reached(.tls)
                guard let value else { return self.finish("无法验证本次 TLS 证书，已断开") }
                self.fingerprint = value
            }
        })
        link = connection
        connection.pathUpdateHandler = { [weak self] path in
            MainActor.assumeIsolated {
                guard let self, self.link != nil, !self.hasTCP else { return }
                self.reached(self.openingStep.pathUpdate(path.status, reason: path.unsatisfiedReason))
            }
        }
        connection.stateUpdateHandler = { [weak self] state in
            MainActor.assumeIsolated { self?.update(state) }
        }
        reached(.checkingTCP)
        armTimeout()
        connection.start(queue: .main)
    }

    private var openingStep: PCStep { step == .checkingTCP ? .tcp : step }

    private func reached(_ next: PCStep) {
        let phase: PCStep = next == .tcp ? .checkingTCP : next
        guard link != nil, phase != step else { return }
        step = phase
        progress(phase)
    }

    private func connected() {
        guard link != nil, !hasTCP else { return }
        hasTCP = true
        reached(.connectedTCP)
    }

    private func update(_ state: NWConnection.State) {
        guard let link else { return }
        switch state {
        case .waiting(let error): failed(error, waiting: true)
        case .failed(let error): failed(error, waiting: false)
        case .cancelled: finish("诊断已取消")
        case .ready:
            guard fingerprint != nil else { return finish("未核对 TLS 主机证书，已断开") }
            reached(.hello)
            armTimeout()
            link.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self] data, _, _, error in
                MainActor.assumeIsolated { self?.readHeader(data, error: error) }
            }
        default: break
        }
    }

    private func failed(_ error: NWError, waiting: Bool) {
        if step == .hello { return finish("TLS 已建立，未收到完整 hello，连接已断开") }
        if hasTCP {
            reached(.tls)
            return finish("TCP 已建立，TLS 握手失败，请核对对端服务和证书")
        }
        var phase = openingStep
        if let path = link?.currentPath, path.status != .satisfied {
            phase = phase.pathUpdate(path.status, reason: path.unsatisfiedReason)
        }
        let issue = phase.transportIssue(error, waiting: waiting)
        reached(issue.step)
        if let reason = issue.failure { finish(reason) }
    }

    private func readHeader(_ data: Data?, error: NWError?) {
        guard let link else { return }
        guard error == nil, let data, data.count == 5 else { return finish("TLS 已建立，未收到完整 hello 消息头") }
        guard let header = try? OfficeWire.header(data), header.kind == .json else {
            return finish("TLS 已建立，首包不是有效的 Handy hello，已断开")
        }
        let size = header.payloadBytes
        link.receive(minimumIncompleteLength: size, maximumLength: size) { [weak self] data, _, _, error in
            MainActor.assumeIsolated {
                guard let self, self.link != nil, let fingerprint = self.fingerprint else { return }
                guard error == nil, let data, data.count == size else { return self.finish("hello 消息不完整，已断开") }
                guard (try? OfficeWire.validatedHello(data, fingerprint: fingerprint)) != nil else {
                    return self.finish("hello 格式无效或与本次 TLS 证书不符，已断开")
                }
                self.reached(.checkedHello)
                self.finish("TCP、TLS、hello 检查通过，已断开。未发起配对。")
            }
        }
    }

    private func armTimeout() {
        timeout?.cancel()
        timeout = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: 10_000_000_000) }
            catch { return }
            guard let self, !Task.isCancelled else { return }
            // A generic .waiting from the TCP stack does not prove the connection was established.
            let message = self.step == .waiting ? PCStep.checkingTCP.timeout : self.step.timeout
            self.finish(message)
        }
    }

    private func finish(_ reason: String) {
        guard link != nil else { return }
        cancel()
        completed(reason)
    }

    public func cancel() {
        timeout?.cancel()
        timeout = nil
        link?.cancel()
        link = nil
        fingerprint = nil
    }

    deinit { timeout?.cancel(); link?.cancel() }
}
