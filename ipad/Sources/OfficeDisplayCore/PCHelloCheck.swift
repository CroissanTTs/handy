import Foundation
import Network

/// Explicit hello-only check, optionally preceded by a single no-payload TCP connection.
/// No signing key, application writes, retry loop, device store or desktop/file access.
@MainActor
public final class PCHelloCheck {
    private let progress: (PCStep) -> Void
    private let attemptEnded: (PCCheckAttempt) -> Void
    private let completed: (String) -> Void
    private var link: NWConnection?
    private var timeout: Task<Void, Never>?
    private var reportTimeout: Task<Void, Never>?
    private var terminalReport: String?
    private var attempt: PCCheckAttempt?
    private var preference = PCPathPreference.system
    private var began: TimeInterval = 0
    private var nextTLS: (() -> Void)?
    private var started = false
    private var cancelled = false
    private var hasTCP = false
    private var fingerprint: String?
    private var step = PCStep.address

    public init(progress: @escaping (PCStep) -> Void,
                attemptEnded: @escaping (PCCheckAttempt) -> Void = { _ in },
                completed: @escaping (String) -> Void) {
        self.progress = progress
        self.attemptEnded = attemptEnded
        self.completed = completed
    }

    public func start(host: String, port: UInt16 = OfficeWire.port, compare: Bool = false,
                      preference: PCPathPreference = .system) {
        guard !started, !cancelled else { return }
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
        let expected = NWEndpoint.hostPort(host: NWEndpoint.Host(destination), port: endpoint)
        self.preference = PCPathPreference.supportsDirect(destination) ? preference : .system
        if compare {
            nextTLS = { [weak self] in
                self?.openTLS(host: destination, port: endpoint, expected: expected, compare: true)
            }
            let plain = NWConnection(to: expected, using: self.preference.parameters(host: destination, tls: nil))
            open(plain, expected: expected, kind: .plain)
        } else {
            openTLS(host: destination, port: endpoint, expected: expected, compare: false)
        }
    }

    private func openTLS(host: String, port: NWEndpoint.Port, expected: NWEndpoint, compare: Bool) {
        // Only the single check has the extra TCP marker. In the comparison the TLS stack
        // must match temporary pairing, including the user's path preference.
        let marker: () -> Void = { [weak self] in
            MainActor.assumeIsolated { self?.connected() }
        }
        let connection = PCTransport.client(host: host, port: port, pin: nil, pair: true,
                                             preference: preference, queue: .main, connected: compare ? nil : marker,
                                             verified: { [weak self] value in
            MainActor.assumeIsolated {
                guard let self, self.link != nil else { return }
                if !compare { self.connected() }
                guard let fingerprint = value.fingerprint else {
                    self.reached(.certificateRejected)
                    return self.finish("无法验证本次 TLS 证书，已断开")
                }
                self.fingerprint = fingerprint
                self.reached(.tls)
            }
        })
        open(connection, expected: expected, kind: compare ? .secure : nil)
    }

    private func open(_ connection: NWConnection, expected: NWEndpoint, kind: PCCheckAttempt.Kind?) {
        guard connection.endpoint == expected else {
            nextTLS = nil
            return completed("连接请求与确认目标不同，已停止")
        }
        link = connection
        attempt = kind.map { PCCheckAttempt(kind: $0, preference: preference) }
        began = ProcessInfo.processInfo.systemUptime
        connection.pathUpdateHandler = { [weak self, weak connection] path in
            MainActor.assumeIsolated {
                guard let self, let connection, self.link === connection, self.terminalReport == nil else { return }
                self.attempt?.observe(path, requested: connection.endpoint)
                guard !self.hasTCP, self.step != .hello, self.step != .checkedHello else { return }
                self.reached(self.openingStep.pathUpdate(path.status, reason: path.unsatisfiedReason))
            }
        }
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            MainActor.assumeIsolated {
                guard let self, let connection, self.link === connection else { return }
                self.update(state)
            }
        }
        if let kind { reached(kind == .plain ? .comparePlain : .compareSecure) }
        reached(.tcp)
        guard link === connection else { return }
        armTimeout()
        connection.start(queue: .main)
    }

    private var openingStep: PCStep { step == .checkingTCP ? .tcp : step }

    private func reached(_ next: PCStep) {
        let phase: PCStep = next == .tcp && attempt?.kind != .secure ? .checkingTCP : next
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
        case .cancelled:
            nextTLS = nil
            finish("诊断已取消")
        case .ready:
            if let path = link.currentPath { attempt?.observe(path, requested: link.endpoint) }
            if attempt?.kind == .plain {
                hasTCP = true
                timeout?.cancel()
                reached(.plainConnected)
            } else {
                guard fingerprint != nil else {
                    reached(.certificateRejected)
                    return finish("未核对 TLS 主机证书，已断开")
                }
                reached(.hello)
                armTimeout()
            }
            if attempt != nil { requestReport(link) }
            else { readHello(link) }
        default: break
        }
    }

    // A report is normally only available after readiness. Treat a missing one
    // as unknown. Bound the wait even for a connection that has already failed.
    private func requestReport(_ connection: NWConnection) {
        reportTimeout = Task { [weak self, weak connection] in
            do { try await Task.sleep(nanoseconds: 200_000_000) }
            catch { return }
            guard let self, let connection, self.link === connection else { return }
            self.afterReport(connection, report: nil)
        }
        connection.requestEstablishmentReport(queue: .main) { [weak self, weak connection] report in
            MainActor.assumeIsolated {
                guard let self, let connection, self.link === connection else { return }
                self.afterReport(connection, report: report)
            }
        }
    }

    private func afterReport(_ connection: NWConnection, report: NWConnection.EstablishmentReport?) {
        guard reportTimeout != nil else { return }
        reportTimeout?.cancel()
        reportTimeout = nil
        if let report {
            attempt?.established(usedProxy: report.usedProxy, proxyConfigured: report.proxyConfigured,
                                 previousAttempts: report.previousAttemptCount)
        }
        if let reason = terminalReport { finish(reason) }
        else if attempt?.kind == .plain { finish("本机普通 TCP 已建立，尚未验证对端服务") }
        else { readHello(connection) }
    }

    private func readHello(_ connection: NWConnection) {
        connection.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self] data, _, _, error in
            MainActor.assumeIsolated { self?.readHeader(data, error: error) }
        }
    }

    private func failed(_ error: NWError, waiting: Bool) {
        if step == .hello { return finish("TLS 已建立，未收到完整 hello，连接已断开") }
        if step == .plainConnected { return finish("本机普通 TCP 已建立后中断，未验证对端服务") }
        if step == .tls { return finish("已收到主机证书，但 TLS 握手失败，未进入 hello") }
        if hasTCP {
            reached(.beforeCertificate)
            return finish("本机 TCP 已建立，TLS 握手失败，尚未收到可核验的主机证书")
        }
        var phase = openingStep
        if let link, let path = link.currentPath {
            attempt?.observe(path, requested: link.endpoint)
            if path.status != .satisfied { phase = phase.pathUpdate(path.status, reason: path.unsatisfiedReason) }
        }
        let issue = phase.transportIssue(error, waiting: waiting)
        if case .posix(.ECONNREFUSED) = error { attempt?.refused = true }
        if waiting { attempt?.waiting(issue.step, error: error) }
        reached(issue.step)
        if let reason = issue.failure {
            guard !waiting, let link, attempt?.kind == .secure, attempt?.refused == false,
                  step == .beforeCertificate || step == .tcp || step == .waiting else { return finish(reason) }
            // The failed TLS connection cannot proceed to hello. Ask only this
            // connection, never the preceding plain TCP socket or a new one.
            timeout?.cancel()
            terminalReport = reason
            requestReport(link)
        }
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
            let opening: PCStep = self.attempt?.kind == .secure ? .tcp : .checkingTCP
            let message = self.step == .waiting ? opening.timeout : self.step.timeout
            self.finish(message)
        }
    }

    private func finish(_ reason: String) {
        guard link != nil else { return }
        let next = nextTLS
        nextTLS = nil
        let blocked = !hasTCP && step.restricted
        close(reason)
        guard !cancelled else { return }
        if let next {
            // Do not re-prompt the user after an explicit network policy restriction.
            if blocked { return completed("第 1 次受限，已停止对照。" + reason) }
            next()
        } else {
            completed(reason)
        }
    }

    public func cancel() {
        cancelled = true
        nextTLS = nil
        close("已取消")
    }

    private func close(_ result: String) {
        timeout?.cancel()
        timeout = nil
        reportTimeout?.cancel()
        reportTimeout = nil
        terminalReport = nil
        link?.cancel()
        link = nil
        fingerprint = nil
        hasTCP = false
        if var finished = attempt {
            attempt = nil
            finished.lastStep = step
            finished.cancelled = cancelled
            finished.result = result
            finished.elapsedMS = Int((ProcessInfo.processInfo.systemUptime - began) * 1000)
            attemptEnded(finished)
        }
    }

    deinit { timeout?.cancel(); reportTimeout?.cancel(); link?.cancel() }
}
