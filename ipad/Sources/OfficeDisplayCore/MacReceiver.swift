#if os(macOS)
import CryptoKit
import Foundation
import Network

public enum MacCompanionState: Equatable {
    case closed, waiting, review(UUID, String, String), approved, connected
}

public enum MacTemporaryAccess: String, CaseIterable, Sendable {
    case view = "仅查看屏幕", control = "屏幕与键鼠", keyboard = "仅键鼠", files = "仅文件"
}

public enum MacHostEvent {
    case companion(MacCompanionState)
    case resizing(Bool)
    case metrics(MacHostMetrics)
    case controlling(width: Int, height: Int)
    case listening(UInt16), review(UUID, String, String), authorized, sharing, fileSessions(Int), disconnected, failed
}

/// Only one primary can hold the desktop. An idle listener can accept another
/// previously paired primary. A second, input-only invitation is session scoped.
@MainActor
public final class MacReceiver {
    #if HANDY_VIDEO_TIMING
    // A cold control in a fresh synthetic host. Never re-enable this for a second peer.
    static func skipMotionPreparationForTrial() { MacPeer.mayPrepareVideo = false }
    #endif

    public typealias Capture = () async throws -> HostPicture
    /// Read the current position without a screen capture. Return nil if the
    /// authorized display or its mapping has changed or is unavailable.
    public typealias ReadCursor = () -> HostCursor?
    public typealias Input = (PCInput?) -> Void
    /// Returns the authorized input coordinate space without capturing a screen.
    public typealias ControllerSize = () -> (Int, Int)?
    /// Only for a previously approved key once the peer has acquired a valid role.
    public typealias Recognition = (_ key: String, _ kind: PCDeviceKind, _ companion: Bool) -> Void
    private let deviceKind: PCDeviceKind?
    private let recognized: Recognition?
    private let names: PCDeviceNames?
    private var primaryGrant, secondGrant: VisitorAdmissions.Grant?
    private var fileNames = MacNameWindow()
    private let listener: NWListener
    private let host: String
    public var certificateFingerprint: String { host }
    private let event: (MacHostEvent) -> Void
    private let cadence: MacStreamCadence
    private let capture: Capture
    private let readCursor: ReadCursor?
    private let caretSource: MacCaretSource?
    private let input: Input
    public private(set) var pairings: MacPairings?
    private var lockedKeys: Set<String>?
    private var lockedViewers = Set<String>()
    private struct Admission {
        let key: String
        let display, input: Bool
        let files: MacFileShare?
        let clipboard: Bool
        var restored = false
    }
    private var admission: Admission?
    // Older Android desktop clients cannot treat a release as a terminal
    // disconnect. The signed format hint only narrows the saved grant.
    private var primaryUnderstandsRelease = false
    public private(set) var temporaryAccess: MacTemporaryAccess?
    private var temporaryDeadline: ContinuousClock.Instant?
    private var temporaryExpiry: Task<Void, Never>?
    private var temporaryDesktopStarted = false
    private var allowed: String? { admission?.key }
    public var primaryIsPairedViewer: Bool {
        guard !stopped, temporaryAccess == nil, admission?.display == true, let allowed else { return false }
        return pairings?.peer(allowed)?.display == true && primary.hasDisplay
    }
    /// Require the saved grant, current scope and negotiated role for wake
    /// and any separately enabled system login view.
    public var primaryHasPairedControl: Bool {
        guard primaryIsPairedViewer, admission?.input == true, let allowed else { return false }
        return pairings?.peer(allowed)?.input == true && primary.configuredForControl
    }
    public var primaryAllowsInput: Bool { primary.protectedSource == nil && admission?.input == true }
    private var reviewName: String?
    private let allowDisplay: Bool
    private let allowInput: Bool
    private let controllerSize: ControllerSize?
    private var shared: MacFileShare?
    private var clipboard: MacClipboardAccess?
    private var clipboardLink: NWConnection?
    private var clipboardSync: MacClipboardChannel?
    private var microphone: MacMicDevice?
    private var microphoneChannel: MacMicChannel?
    private weak var offeredToDesktop: NWConnection?
    public var onMicrophoneActivity: ((Bool) -> Void)?

    /// Changes are local. Removing or replacing the approved device revokes a live writer immediately.
    public func setMicrophone(_ device: MacMicDevice?) {
        guard microphone !== device else { return }
        stopMicrophone()
        offeredToDesktop = nil
        microphone = allowDisplay && allowInput && !stopped ? device : nil
    }

    private func stopMicrophone() {
        guard let channel = microphoneChannel else { return }
        microphoneChannel = nil
        channel.close()
        onMicrophoneActivity?(false)
    }

    private var pairedMicrophone: MacMicDevice? {
        guard lockedKeys == nil, primaryHasPairedControl, reviewName == nil, companion?.review == nil,
              primary.protectedSource == nil, !primary.coverBlocksInput else { return nil }
        return microphone
    }

    private func stopClipboardSync() {
        clipboardSync?.close()
        clipboardSync = nil
    }
    private var fileSessions = 0
    private struct ReleaseOffer {
        let token: String
        let owner: ObjectIdentifier
        let expires: ContinuousClock.Instant
    }
    private var releases = [String: ReleaseOffer]()
    private var incoming: [UUID: (link: NWConnection, operation: Task<Void, Never>)] = [:]
    private var stopped = false
    private var ownership = MacInputOwnership()
    /// Changes when consecutive mouse presses cannot belong to the same desktop controller.
    public var pointerEpoch: UInt64 { ownership.pointerEpoch }
    private let allowDisplayPause: Bool
    private let onDisplayPause: (Bool) -> Void
    private let onDisplayWake: () -> Void
    private let onLoginInput: (UUID, PCInput) -> Void
    private let onDesktopConflict: (PCDesktopConflict) -> Void
    private func pairedClipboard(requireIdle: Bool = true) -> MacClipboardAccess? {
        guard primaryHasPairedControl, let key = allowed,
              admission?.clipboard == true, pairings?.peer(key)?.clipboard == true,
              (!requireIdle || clipboardLink == nil), reviewName == nil, companion?.review == nil,
              primary.protectedSource == nil else { return nil }
        return clipboard
    }

    private func offerMicrophone() -> Bool {
        guard pairedMicrophone != nil, let display = primary.active else { return false }
        offeredToDesktop = display
        return true
    }

    private lazy var primary = MacPeer(
        allowDisplay: allowDisplay, allowInput: allowInput, files: shared?.legacy == true, fileBrowser: shared != nil,
        clipboard: clipboard != nil, clipboardCopy: clipboard?.supportsCopy == true,
        inputClipboard: { [weak self] in self?.pairedClipboard() },
        offersMicrophone: { [weak self] in self?.offerMicrophone() == true }, cadence: cadence,
        controllerSize: controllerSize, readCursor: readCursor,
        caretSource: { [weak self] in
            guard let self, self.primaryHasPairedControl, self.reviewName == nil else { return nil }
            return self.caretSource
        }, capture: capture,
        allowDisplayPause: allowDisplayPause,
        pauseChanged: { [weak self] paused in
            guard let self else { return }
            if paused {
                self.stopMicrophone()
                self.stopClipboardSync()
                self.clipboardLink?.cancel()
                self.clipboardLink = nil
                for up in self.ownership.release(.primary) { self.input(up) }
            }
            self.onDisplayPause(paused)
        },
        input: { [weak self] in self?.route($0, from: .primary) },
        event: { [weak self] in self?.primaryEvent($0) })
    private var companion: MacPeer?
    private var controllerKey: String?
    private var invitation: Task<Void, Never>?
    private var inviteDeadline: ContinuousClock.Instant?

    public init(identity: MacHostIdentity, loopback: Bool = false,
                sharedFolder: URL? = nil, deviceFiles: Bool = false, fileWrite: Bool? = nil,
                allowDisplay: Bool = true, allowInput: Bool = false, clipboard: MacClipboardAccess? = nil,
                controllerSize: ControllerSize? = nil, readCursor: ReadCursor? = nil, caretSource: MacCaretSource? = nil,
                cadence: MacStreamCadence = .standard,
                deviceKind: PCDeviceKind? = nil, recognized: Recognition? = nil,
                deviceNames: PCDeviceNames? = nil, pairings: MacPairings? = nil,
                allowDisplayPause: Bool = true, onDisplayPause: @escaping (Bool) -> Void = { _ in },
                onDisplayWake: @escaping () -> Void = {},
                onLoginInput: @escaping (UUID, PCInput) -> Void = { _, _ in },
                onDesktopConflict: @escaping (PCDesktopConflict) -> Void = { _ in },
                capture: @escaping Capture, input: @escaping Input,
                event: @escaping (MacHostEvent) -> Void) throws {
        guard allowDisplay || (allowInput && controllerSize != nil) || sharedFolder != nil || deviceFiles else {
            throw TransferError.permission
        }
        self.allowDisplayPause = allowDisplayPause
        self.onDisplayPause = onDisplayPause
        self.onDisplayWake = onDisplayWake
        self.onLoginInput = onLoginInput
        self.onDesktopConflict = onDesktopConflict
        if sharedFolder != nil || deviceFiles {
            shared = try MacFileShare(folder: sharedFolder, device: deviceFiles, writable: fileWrite ?? !deviceFiles)
        } else { shared = nil }
        self.allowDisplay = allowDisplay
        self.allowInput = allowInput
        self.clipboard = allowDisplay && allowInput ? clipboard : nil
        self.controllerSize = allowInput ? controllerSize : nil
        guard pairings == nil || pairings?.host == identity.fingerprint else { throw MacPairings.Failure.invalid }
        self.pairings = pairings
        self.host = identity.fingerprint
        let localKind = deviceKind?.platform == "macos" ? deviceKind : nil
        self.deviceKind = localKind
        self.recognized = recognized
        names = deviceNames
        self.readCursor = allowDisplay ? readCursor : nil
        self.caretSource = allowDisplay && allowInput ? caretSource : nil
        self.capture = capture
        self.cadence = cadence
        self.input = input
        self.event = event
        let tls = NWProtocolTLS.Options()
        guard let local = sec_identity_create(try identity.identity()) else { throw MacHostIdentity.Failure.credentials }
        sec_protocol_options_set_local_identity(tls.securityProtocolOptions, local)
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        if loopback, let name = PCTransport.regionsALPN {
            sec_protocol_options_add_tls_application_protocol(tls.securityProtocolOptions, name)
        }
        if pairings != nil {
            sec_protocol_options_add_tls_application_protocol(tls.securityProtocolOptions, PCDesktopPresence.alpn)
        }
        if deviceNames != nil {
            sec_protocol_options_add_tls_application_protocol(tls.securityProtocolOptions, DeviceNameV1.alpn)
        }
        for name in PCTransport.protocols(split: true, dictionary: true, hints: localKind != nil) {
            sec_protocol_options_add_tls_application_protocol(tls.securityProtocolOptions, name)
        }
        let tcp = NWProtocolTCP.Options()
        tcp.noDelay = true
        let params = NWParameters(tls: tls, tcp: tcp)
        if loopback { params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any) }
        listener = try NWListener(using: params, on: loopback ? .any : NWEndpoint.Port(rawValue: OfficeWire.port)!)
    }

    /// The approved source signaled a changed screen. It cannot start a stream or
    /// shorten any network delay, and carries no display contents.
    public func displayChanged() {
        guard !stopped, allowDisplay else { return }
        primary.displayChanged()
    }

    /// Only the current capture feed should report completed display surfaces.
    /// Observe the source rhythm without forcing another capture or bypassing ACKs.
    public func surfaceAvailable() {
        guard !stopped, allowDisplay else { return }
        primary.displayChanged(surface: true)
    }

    public func start() {
        listener.stateUpdateHandler = { [weak self] state in
            MainActor.assumeIsolated {
                guard let self, !self.stopped else { return }
                switch state {
                case .ready: if let port = self.listener.port { self.event(.listening(port.rawValue)) }
                case .failed: self.stop(); self.event(.failed)
                default: break
                }
            }
        }
        listener.newConnectionHandler = { [weak self] link in
            MainActor.assumeIsolated {
                guard let self, !self.stopped, self.incoming.count < 6 else { return link.cancel() }
                let id = UUID()
                let operation = Task { [weak self] in
                    guard let self else { return link.cancel() }
                    defer { self.incoming[id] = nil }
                    await self.accept(link)
                }
                self.incoming[id] = (link, operation)
            }
        }
        listener.start(queue: .main)
    }

    /// Independent challenges keep an in-progress transfer from taking over a viewer or its input.
    private func accept(_ link: NWConnection) async {
        guard !stopped, !Task.isCancelled else { return link.cancel() }
        let channel = PCStream(link)
        // A challenge opened before an invitation or left over from an old one cannot claim it.
        let invited = companion
        // Bind the challenge itself to this display. A stale channel cannot
        // regain clipboard permission after a new session with the same key.
        let display = primary.clipboardDisplay
        let microphoneDisplay = primary.controlDisplay
        let microphoneOffer = microphone
        let address = MacNameWindow.source(link)
        let primaryNames = primary.nameSession
        let secondNames = companion?.nameSession
        let fileOffer = fileNames.candidate(allowed, address)
        link.stateUpdateHandler = { [weak self, weak link] state in
            MainActor.assumeIsolated {
                guard let self, let link else { return }
                switch state {
                case .failed, .cancelled:
                    if self.primary.owns(link) { self.primary.close() }
                    else if self.companion?.active === link { self.companion?.close() }
                default: break
                }
            }
        }
        link.start(queue: .main)
        var handedOff = false
        defer { if !handedOff { link.cancel() } }
        do {
            let nonce = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }.base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
                .replacingOccurrences(of: "=", with: "")
            try await channel.send(OfficeWire.message(["type": "hello", "host": host, "nonce": nonce]), timeout: 10)
            let data = try await channel.json(timeout: 10)
            guard !stopped, !Task.isCancelled else { return }
            if lockedKeys != nil || primary.protectedSource != nil, PCTransport.selected(link) == DeviceNameV1.alpn {
                throw TransferError.permission
            }
            if PCTransport.selected(link) == DeviceNameV1.alpn {
                guard !stopped, !Task.isCancelled, let address, let names else { throw TransferError.permission }
                let proof = try DeviceNameWire.proof(data, pin: host, nonce: nonce)
                let secondary = proof.key == controllerKey
                guard let grant = secondary ? secondGrant : primaryGrant,
                      grant.key == "pc:" + proof.key, grant.lease.valid else { throw TransferError.permission }
                let peer = secondary ? companion : primary
                let live = peer?.nameSession
                let challenge = secondary ? secondNames : primaryNames
                let matching = MacNameWindow.matches(address, source: MacNameWindow.source(peer?.active),
                                                     live: live, challenge: challenge)
                let files = fileNames.take(proof.key, address, nonceLease: fileOffer)
                guard let session = matching ? live : files else { throw TransferError.permission }
                try await names.respond(channel, pin: host, nonce: nonce, ip: MacNameWindow.ipv4(address),
                                        grant: grant, session: session)
                return
            }
            let fields = try JSONDecoder().decode([String: String].self, from: data)
            var required: Set<String> = ["type", "key", "signature", "codec", "name"]
            if let codec = fields["codec"], PCChannel(rawValue: codec)?.needsSession == true {
                required.insert("session")
            }
            guard Set(fields.keys) == required else {
                throw OfficeWire.Failure.invalidIdentity
            }
            let proof = try JSONDecoder().decode(PCProof.self, from: data)
            _ = try proof.verify(host: host, nonce: nonce)
            let dictionary = PCTransport.usesDictionary(link)
            guard !dictionary || proof.codec == .splitDesktop,
                  PCTransport.validHintChannel(proof.codec, selected: PCTransport.selected(link))
            else { throw TransferError.permission }
            guard !stopped, !Task.isCancelled else { return }
            if proof.codec.isDesktopQuery {
                return try await answerStatus(proof, channel: channel)
            }
            if proof.codec == .desktopRelease {
                guard PCTransport.selected(link) == nil, let owner = verifiedOwner(proof)
                else { return try await channel.message(["type": "error", "code": -4]) }
                // No suspension between checking this exact owner and closing
                // its admission to further input. A second claimant must fail.
                releases.removeAll()
                primary.endForRelease()
                for delay in [20, 40, 80, 160, 320, 640] where primary.active === owner {
                    try await Task.sleep(for: .milliseconds(delay))
                }
                guard !stopped, !Task.isCancelled, primary.active !== owner else { return }
                return try await channel.message(["type": "desktop_released"])
            }
            let desktop = proof.codec == .desktop || proof.codec == .splitDesktop
            // Android RC 8 only accepts type, code and reason. RC 9 uses
            // "Handy Android v2" on the desktop, not necessarily on the
            // release or input socket. This hint never grants permission.
            let understandsRelease = desktop && proof.name != "Handy Android"
            if desktop, lockedKeys == nil, temporaryAccess == nil, !PCProof.isVisitor(proof.name),
               proof.key != controllerKey, proof.key == allowed || pairings?.peer(proof.key) != nil,
               primary.active != nil || (proof.key != allowed && fileSessions > 0) {
                try await waitForRelease(of: primary.active, key: proof.key)
                // Recheck all authority after yielding. A new owner, lock,
                // revoke, temporary invitation or cancellation takes priority.
                guard !stopped, !Task.isCancelled, case .ready = link.state else { return }
            }
            if let lockedKeys {
                guard !PCProof.isVisitor(proof.name),
                      proof.codec == .desktop || proof.codec == .splitDesktop,
                      lockedKeys.contains(proof.key) else { throw TransferError.permission }
                // Legacy viewers understand "busy". Only a signed, known
                // desktop learns the reason. No admission is created here.
                return try await channel.message(["type": "error", "code": -3, "reason": "host_locked"])
            }
            if primary.protectedSource != nil {
                guard !PCProof.isVisitor(proof.name), pairings?.peer(proof.key)?.display == true,
                      desktop || proof.codec == .splitInput else { throw TransferError.permission }
            }
            if let deadline = temporaryDeadline, deadline <= .now {
                endTemporaryAccess()
                throw TransferError.permission
            }
            // Do not let a late guest file, clipboard or desktop request
            // resume a broader saved grant for the same public key.
            if proof.codec != .pair, PCProof.isVisitor(proof.name),
               temporaryAccess == nil || allowed != proof.key {
                return try await channel.message(["type": "error", "code": -4])
            }
            if proof.codec == .microphone {
                // A secondary socket cannot restore a grant or displace the current desktop.
                guard proof.key == allowed, PCTransport.isSplit(link), !PCProof.isVisitor(proof.name),
                      let parent = proof.session, parent != nonce, primary.boundDesktopParent == parent,
                      let microphoneDisplay, primary.controlDisplay === microphoneDisplay,
                      offeredToDesktop === microphoneDisplay,
                      let device = microphoneOffer, pairedMicrophone === device, microphoneChannel == nil else {
                    throw TransferError.permission
                }
                let worker = MacMicChannel(stream: channel) { [weak self, weak microphoneDisplay] in
                    guard let self, let microphoneDisplay else { return false }
                    return self.allowed == proof.key && self.primary.controlDisplay === microphoneDisplay &&
                        self.primary.boundDesktopParent == parent && self.pairedMicrophone === device
                }
                microphoneChannel = worker
                await worker.serve(device) { [weak self] in self?.onMicrophoneActivity?(true) }
                if microphoneChannel === worker { stopMicrophone() }
                return
            }
            if proof.codec == .splitInput {
                guard proof.key == allowed, PCTransport.isSplit(link), admission?.input == true, let parent = proof.session
                else { throw TransferError.permission }
                guard primary.attach(link, parent: parent) else {
                    return try await channel.message(["type": "error", "code": -4])
                }
            } else if proof.codec == .pair {
                let id = UUID()
                let check = try proof.checkCode()
                // A second review must not narrow an already open transfer
                // while its old capability is still in use.
                if primary.active == nil, temporaryAccess == nil, fileSessions == 0, clipboardLink == nil,
                   allowed == nil || allowed == proof.key || canChangePrimary {
                    reviewName = proof.name
                    primary.begin(link, review: (id, proof.key))
                    event(.review(id, proof.name, check))
                } else if !PCProof.isVisitor(proof.name), let companion, invited === companion, companion.active == nil,
                          controllerKey == nil, proof.key != allowed, companionSize() != nil {
                    companion.begin(link, review: (id, proof.key))
                    event(.companion(.review(id, proof.name, check)))
                } else {
                    return try await channel.message(["type": "denied"])
                }
            } else if proof.key == controllerKey, let companion, invited === companion {
                guard proof.codec == .desktop else { throw TransferError.permission }
                guard companionSize() != nil else { return try await channel.message(["type": "error", "code": -6]) }
                guard companion.active == nil else { return try await refuseBusy(channel, peer: companion) }
                companion.begin(link, exchange: exchange(link, key: proof.key, secondary: true))
            } else {
                // Only a fresh signature can restore a saved grant. Intersect
                // each permission with this listener. Never substitute a newly
                // selected folder for the device-file permission.
                if proof.key != allowed, let saved = pairings?.peer(proof.key),
                   desktop || (proof.codec == .fileBrowser && saved.deviceFiles && shared?.device == true) {
                    let screen = saved.display && allowDisplay
                    let input = saved.input && allowInput
                    if desktop && (!(screen || input) || (proof.codec == .splitDesktop && !screen)) {
                        return try await channel.message(["type": "error", "code": -6, "reason": "scope"])
                    }
                    guard canChangePrimary else {
                        let claimant = understandsRelease ? proof.key : nil
                        return try await refuseBusy(channel, desktop: desktop, claimant: claimant)
                    }
                    var files: MacFileShare?
                    if saved.deviceFiles, let shared, shared.device {
                        files = try MacFileShare(folder: nil, device: true, writable: saved.fileWrite && shared.writable)
                    }
                    grant(Admission(key: proof.key, display: screen, input: input, files: files,
                                    clipboard: saved.clipboard && screen && input && clipboard != nil, restored: true))
                    event(.authorized)
                }
                guard let admission, admission.key == proof.key, !stopped else {
                    if desktop, pairings != nil {
                        return try await channel.message(["type": "error", "code": -2, "reason": "pairing_required"])
                    }
                    throw TransferError.permission
                }
                if proof.codec == .clipboardSync {
                    guard PCTransport.isSplit(link), !PCProof.isVisitor(proof.name), let parent = proof.session,
                          parent != nonce, primary.boundDesktopParent == parent,
                          let display, primary.clipboardDisplay === display, clipboardSync == nil,
                          let source = pairedClipboard(requireIdle: false)?.sync, source.permitted() else {
                        return try await channel.message(["type": "error", "code": -8])
                    }
                    let worker = MacClipboardChannel(stream: channel, sync: MacClipboardSync(host: source),
                        current: { [weak self, weak display] in
                            guard let self, let display else { return false }
                            return self.primary.clipboardDisplay === display && self.primary.boundDesktopParent == parent &&
                                self.allowed == proof.key && self.pairedClipboard(requireIdle: false)?.sync != nil &&
                                source.permitted()
                        })
                    clipboardSync = worker
                    await worker.serve()
                    if clipboardSync === worker { clipboardSync = nil }
                    return
                }
                if proof.codec == .clipboard {
                    // This peer is already authenticated. A missing clipboard grant must
                    // not look like a lost pairing or invalidate the desktop session.
                    guard admission.clipboard, let clipboard, let display, primary.clipboardDisplay === display,
                          clipboardLink == nil, companion?.review == nil else {
                        return try await channel.message(["type": "error", "code": -8])
                    }
                    clipboardLink = link
                    defer { if clipboardLink === link { clipboardLink = nil } }
                    try await clipboard.serve(channel) {
                        !self.stopped && self.clipboardLink === link && self.allowed == proof.key &&
                            self.companion?.review == nil && self.primary.clipboardDisplay === display
                    }
                    return
                }
                if let shared = admission.files, proof.codec == .fileBrowser || (proof.codec == .files && shared.legacy) {
                    guard primary.review == nil else { throw TransferError.permission }
                    fileSessions += 1
                    event(.fileSessions(fileSessions))
                    defer {
                        fileSessions -= 1
                        if !stopped { event(.fileSessions(fileSessions)) }
                    }
                    do {
                        let owner = proof.key
                        try await channel.serveFiles(shared, tree: proof.codec == .fileBrowser) { [weak self] in
                            guard let self, !self.stopped, let address, self.allowed == owner,
                                  self.primaryGrant?.lease.valid == true else { return }
                            self.fileNames.allow(owner, address)
                        }
                    }
                    catch is CancellationError { return }
                    catch TransferError.permission {
                        try? await channel.message(["type": "error", "code": -2, "message": "permission"])
                    }
                    catch TransferError.checksum {
                        try? await channel.message(["type": "error", "code": -7, "message": "checksum"])
                    }
                    catch { try? await channel.message(["type": "error", "code": -7]) }
                    return
                }
                let split = proof.codec == .splitDesktop
                if split {
                    guard dictionary || PCTransport.isPrimarySplit(link) else { throw TransferError.permission }
                    guard admission.display else {
                        // File-only and controller-only approvals retain the v3 denial code.
                        let code = admission.restored ? -6 : -2
                        return try await channel.message(["type": "error", "code": code, "reason": "scope"])
                    }
                } else {
                    guard proof.codec == .desktop, admission.display || (admission.input && controllerSize != nil) else {
                        throw TransferError.permission
                    }
                }
                guard primary.active == nil else { return try await refuseBusy(channel) }
                primary.configureAccess(display: admission.display, input: admission.input,
                                        files: admission.files?.legacy == true,
                                        fileBrowser: admission.files != nil,
                                        clipboard: admission.clipboard && clipboard != nil)
                temporaryDesktopStarted = temporaryAccess != nil
                primaryUnderstandsRelease = understandsRelease
                primary.begin(link, splitSession: split ? nonce : nil,
                              exchange: exchange(link, key: proof.key, secondary: false))
            }
            handedOff = true
        } catch {
            try? await channel.message(["type": "error", "code": -2])
        }
    }

    private func exchange(_ link: NWConnection, key: String, secondary: Bool) -> MacDeviceExchange? {
        guard temporaryAccess == nil, let deviceKind, PCTransport.usesHints(link) else { return nil }
        return MacDeviceExchange(local: deviceKind, valid: { [weak self] in
            guard let self, !self.stopped else { return false }
            return (secondary ? self.controllerKey : self.allowed) == key
        }, observed: { [weak self] kind in self?.recognized?(key, kind, secondary) })
    }

    /// A new TLS connection can overtake stop/FIN on the old display or
    /// input connection. Give a known peer a bounded handoff window without
    /// taking any authorization snapshots across the suspension.
    private func waitForRelease(of previous: NWConnection?, key: String) async throws {
        for delay in [20, 60, 120, 200] {
            try Task.checkCancellation()
            guard !stopped, lockedKeys == nil, primary.active === previous,
                  primary.review == nil, temporaryAccess == nil,
                  previous != nil || (key != allowed && fileSessions > 0) else { return }
            try await Task.sleep(for: .milliseconds(delay))
        }
    }

    private func verifiedOwner(_ proof: PCProof) -> NWConnection? {
        guard !PCProof.isVisitor(proof.name), let offer = releases[proof.key],
              offer.token == proof.session, offer.expires > .now,
              let owner = releasableDesktop(for: proof.key), offer.owner == ObjectIdentifier(owner)
        else { return nil }
        return owner
    }

    /// Probes never enter admission, wake a display, issue an offer or reset a lease.
    private func answerStatus(_ proof: PCProof, channel: PCStream) async throws {
        if let lockedKeys {
            guard !PCProof.isVisitor(proof.name), lockedKeys.contains(proof.key) else {
                return try await channel.message(["type": "error", "code": -2])
            }
            guard proof.codec == .desktopStatus, lockedViewers.contains(proof.key) else {
                return try await channel.message(["type": "error", "code": -6])
            }
            return try await channel.message(["type": "desktop_status", "state": "host_locked"])
        }
        guard !PCProof.isVisitor(proof.name), let saved = pairings?.peer(proof.key) else {
            return try await channel.message(["type": "error", "code": -2])
        }
        guard saved.display, allowDisplay else {
            return try await channel.message(["type": "error", "code": -6])
        }
        if proof.codec == .desktopOwner {
            guard let owner = verifiedOwner(proof), let id = allowed else {
                return try await channel.message(["type": "error", "code": -4])
            }
            // Use only the active peer's authenticated name, never a host-local
            // private alias. Revalidate the entire offer after crossing actors.
            let profile = try? await names?.snapshot().visitors[id]
            guard !Task.isCancelled, id == allowed, verifiedOwner(proof) === owner else {
                return try await channel.message(["type": "error", "code": -4])
            }
            let label = PCDesktopPresence.safeName(profile?.name) ??
                PCDesktopPresence.safeName(pairings?.peer(id)?.name)
            return try await channel.message(["type": "desktop_owner", "controller_name": label ?? ""])
        }
        let value: String
        if let conflict = primary.conflict { value = conflict.rawValue }
        else if temporaryAccess != nil { value = PCDesktopConflict.temporary.rawValue }
        else if let conflict = companion?.conflict { value = conflict.rawValue }
        else if proof.key != allowed && fileSessions > 0 { value = PCDesktopConflict.transfer.rawValue }
        else if proof.key != allowed && !canChangePrimary { value = PCDesktopConflict.transition.rawValue }
        else { value = "idle" }
        try await channel.message(["type": "desktop_status", "state": value])
    }

    private func releasableDesktop(for claimant: String) -> NWConnection? {
        guard !stopped, allowDisplay, allowInput, lockedKeys == nil, primary.protectedSource == nil,
              primaryUnderstandsRelease, primaryHasPairedControl,
              claimant != allowed, let grant = pairings?.peer(claimant),
              grant.display, grant.input, companion == nil, reviewName == nil,
              fileSessions == 0, clipboardLink == nil, primary.conflict == .active || primary.conflict == .paused
        else { return nil }
        return primary.active
    }

    private func refuseBusy(_ channel: PCStream, desktop: Bool = true, peer: MacPeer? = nil,
                            claimant: String? = nil) async throws {
        guard desktop else { return try await channel.message(["type": "error", "code": -3]) }
        let reason: PCDesktopConflict
        if let conflict = (peer ?? primary).conflict { reason = conflict }
        else if temporaryAccess != nil { reason = .temporary }
        else if fileSessions > 0 { reason = .transfer }
        else { reason = .transition }
        var reply: [String: Any] = ["type": "error", "code": -3, "reason": reason.rawValue]
        if let claimant, let owner = releasableDesktop(for: claimant) {
            let token = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }.base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
                .replacingOccurrences(of: "=", with: "")
            releases = releases.filter { $0.value.expires > .now }
            releases[claimant] = ReleaseOffer(token: token, owner: ObjectIdentifier(owner),
                                              expires: .now + .seconds(60))
            reply["release"] = token
        }
        onDesktopConflict(reason)
        try await channel.message(reply)
    }

    private var canChangePrimary: Bool {
        pairings != nil && temporaryAccess == nil && primary.active == nil && companion == nil &&
            fileSessions == 0 && clipboardLink == nil
    }

    private func clearAdmission() {
        stopMicrophone()
        stopClipboardSync()
        primaryUnderstandsRelease = false
        releases.removeAll()
        temporaryExpiry?.cancel()
        temporaryExpiry = nil
        temporaryAccess = nil
        temporaryDeadline = nil
        temporaryDesktopStarted = false
        admission = nil
        fileNames.clear()
        if let primaryGrant { names?.revoke(primaryGrant); self.primaryGrant = nil }
    }

    private func grant(_ value: Admission) {
        clearAdmission()
        admission = value
        if primary.protectedSource == nil { primaryGrant = try? names?.admit(value.key, control: value.input) }
    }

    /// Only a live, locally confirmed primary review can create a durable
    /// pairing. A failed save leaves the review open and grants nothing.
    public func remember(_ id: UUID) throws {
        guard !stopped, let pairings, let pending = primary.review, pending.0 == id,
              let reviewName, !PCProof.isVisitor(reviewName), allowDisplay || allowInput else { throw MacPairings.Failure.changed }
        try saveScope(in: pairings, key: pending.1, name: reviewName)
        decide(id, allow: true)
    }

    private func saveScope(in book: MacPairings, key: String, name: String) throws {
        let device = shared?.device == true
        try book.remember(key: key, name: name, display: allowDisplay, input: allowInput,
                          deviceFiles: device, fileWrite: device && shared?.writable == true,
                          clipboard: clipboard != nil)
    }

    /// An explicit owner action for a previously narrowed device. Do not
    /// modify the capabilities of an open desktop or an in-flight transfer.
    public func applyCurrentScope(to peer: MacPairings.Peer) throws {
        guard !stopped, let pairings, canChangePrimary, pairings.peer(peer.id) == peer,
              allowDisplay || allowInput else { throw MacPairings.Failure.changed }
        try saveScope(in: pairings, key: peer.id, name: peer.name)
        if allowed == peer.id { clearAdmission() }
    }

    public func allowTemporarily(_ id: UUID, access: MacTemporaryAccess) {
        allowTemporarily(id, access: access, until: .now + .seconds(15 * 60))
    }

    func allowTemporarily(_ id: UUID, access: MacTemporaryAccess, until deadline: ContinuousClock.Instant) {
        guard !stopped, let pending = primary.review, pending.0 == id, deadline > .now else { return }
        let display = access == .view || access == .control
        let input = access == .control || access == .keyboard
        guard !display || allowDisplay, !input || allowInput, access != .files || shared != nil else { return }
        let notifyTemporary = PCProof.acceptsTemporaryFlag(reviewName)
        reviewName = nil
        clearAdmission()
        // No durable pairing, name exchange, clipboard or second controller.
        admission = Admission(key: pending.1, display: display, input: input,
                              files: access == .files ? shared : nil, clipboard: false)
        temporaryAccess = access
        temporaryDeadline = deadline
        temporaryExpiry = Task { [weak self] in
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard !Task.isCancelled, self?.temporaryDeadline == deadline else { return }
            self?.endTemporaryAccess()
        }
        primary.answer(true, temporary: notifyTemporary)
        event(.authorized)
    }

    public func endTemporaryAccess() {
        guard temporaryAccess != nil else { return }
        clearAdmission()
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        if primary.active != nil { primary.close() } else { event(.disconnected) }
    }

    /// Forgetting a device invalidates all its channels and any outstanding
    /// challenge. Inactive peers can be removed without closing a different desktop.
    public func forget(_ key: String) throws {
        guard !stopped, let pairings else { throw MacPairings.Failure.changed }
        try pairings.remove(key)
        releases[key] = nil
        if primary.review?.1 == key { primary.close() }
        if controllerKey == key || companion?.review?.1 == key { revokeController() }
        guard key == allowed else { return }
        clearAdmission()
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        clipboardLink?.cancel()
        revokeController()
        primary.close()
    }

    public func decide(_ id: UUID, allow: Bool) {
        guard !stopped else { return }
        if let pending = primary.review, pending.0 == id {
            // Real visitor reviews must choose an explicit temporary scope.
            if allow, pairings != nil, PCProof.isVisitor(reviewName) { return }
            reviewName = nil
            if allow {
                grant(Admission(key: pending.1, display: allowDisplay, input: allowInput,
                                files: shared, clipboard: clipboard != nil))
            }
            primary.answer(allow)
            if allow { event(.authorized) }
        } else if let companion, let pending = companion.review, pending.0 == id {
            let permit = allow && pending.1 != allowed && companionSize() != nil
            if permit {
                controllerKey = pending.1
                secondGrant = try? names?.admit(pending.1, control: allowInput, secondary: true)
                cancelInvitation()
            }
            companion.answer(permit)
            if permit { event(.companion(.approved)) }
        }
    }

    // Check current input permission and display identity, then use the same pixel coordinates
    // as the visible desktop. The standalone controller's logical size can differ on Retina.
    private func companionSize() -> (Int, Int)? {
        guard !stopped, primary.protectedSource == nil, temporaryAccess == nil,
              admission?.input == true, controllerSize?() != nil else { return nil }
        if let inviteDeadline, .now >= inviteDeadline { return nil }
        return primary.displayedSize
    }

    public func inviteController() {
        inviteController(until: .now + .seconds(90))
    }

    func inviteController(until deadline: ContinuousClock.Instant) {
        guard companion == nil, companionSize() != nil, deadline > .now else { return }
        inviteDeadline = deadline
        companion = MacPeer(
            allowDisplay: false, allowInput: true, files: false,
            controllerSize: { [weak self] in self?.companionSize() },
            capture: { throw CancellationError() },
            input: { [weak self] in self?.route($0, from: .companion) },
            event: { [weak self] in self?.companionEvent($0) })
        invitation = Task { [weak self] in
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard !Task.isCancelled else { return }
            self?.revokeController()
        }
        event(.companion(.waiting))
    }

    private func cancelInvitation() {
        invitation?.cancel()
        invitation = nil
        inviteDeadline = nil
    }

    public func revokeController() {
        guard let peer = companion else { return }
        companion = nil
        controllerKey = nil
        if let secondGrant { names?.revoke(secondGrant); self.secondGrant = nil }
        cancelInvitation()
        peer.close()
        event(.companion(.closed))
    }

    private func primaryEvent(_ update: MacHostEvent) {
        if case .disconnected = update {
            offeredToDesktop = nil
            stopMicrophone()
            stopClipboardSync()
            primaryUnderstandsRelease = false
            releases.removeAll()
        }
        // The pairing response also closes its socket. Only consume a
        // one-session desktop grant after the actual desktop was opened.
        if case .disconnected = update, temporaryDesktopStarted { clearAdmission() }
        if case .resizing(true) = update {
            stopMicrophone()
            stopClipboardSync()
            for up in ownership.release() { input(up) }
            // The display ACK cannot order input still in flight on a separate TCP link.
            // Keep its approved key but require a fresh channel with the new dimensions.
            if controllerKey != nil { companion?.endForResize() }
            else { revokeController() }
        }
        event(update)
    }

    private func companionEvent(_ update: MacHostEvent) {
        guard companion != nil else { return }
        switch update {
        case .controlling: event(.companion(.connected))
        case .disconnected:
            if controllerKey != nil, controllerSize?() != nil { event(.companion(.approved)) }
            else { revokeController() }
        default: break
        }
    }

    private func route(_ value: PCInput?, from owner: MacInputOwnership.Owner) {
        if let value {
            guard !primary.coverBlocksInput else { return }
            if primary.protectedSource != nil {
                guard owner == .primary, primaryHasPairedControl else { return }
                // Login input has no path to the ordinary desktop handler, clipboard
                // or input ownership queue. It must name the still-current source.
                if let session = primary.presentedLogin {
                    onLoginInput(session, value)
                    return
                }
                guard primary.canWakeFromCover else { return }
                switch value {
                case .click(_, _, _, true), .button(_, true): onDisplayWake()
                default: break
                }
                return
            }
            if let accepted = ownership.accept(value, from: owner) {
                primary.noteInput(accepted, primary: owner == .primary,
                                  animated: ownership.expectsAnimation(accepted, from: owner))
                input(accepted)
            }
        } else if owner == .primary {
            stopMicrophone()
            stopClipboardSync()
            clipboardLink?.cancel()
            clipboardLink = nil
            revokeController()
            // Deliver the same ordered releases as a pause even if the peer
            // closes its input socket without sending the final key-ups.
            for up in ownership.release() { input(up) }
            input(nil)
        } else {
            for up in ownership.release(.companion) { input(up) }
        }
    }

    public func revokeClipboard() {
        stopClipboardSync()
        clipboard = nil
        primary.clipboard = false
        clipboardLink?.cancel()
        clipboardLink = nil
    }

    /// A stale or suspended SCStream must not tear down a signed transport.
    /// Require a new base and input fence, even for identical output sizes.
    public func refreshDesktop() {
        guard !stopped else { return }
        stopMicrophone()
        // Waking a display invalidates the waiting card too. A refresh can
        // only re-sample the current source, never lift console protection.
        primary.replaceSource(primary.protectedSource)
    }

    /// Keep only a previously approved display. Even on a live connection
    /// the locked source cannot use the desktop sampler, cursor or input.
    @discardableResult
    public func protectDesktop(capture: @escaping Capture) -> Bool {
        releases.removeAll()
        guard !stopped, lockedKeys == nil, allowDisplay, let pairings else { return false }
        if primary.protectedSource != nil { return true }
        let saved = allowed.flatMap { pairings.peer($0) }
        let keep = temporaryAccess == nil && saved?.display == true && admission?.display == true &&
            (admission?.input != true || saved?.input == true) && primary.hasDisplay
        cancelSecondaryAccess()
        if !keep {
            clearAdmission()
            primary.close()
        }
        primary.replaceSource { [weak self] in
            let picture = try await capture()
            // Revalidate the negotiated grant at the transport boundary as
            // well as in the app. A buggy provider must fail closed.
            if picture.loginSession != nil {
                guard let self, self.primary.protectedSource != nil, self.primaryHasPairedControl
                else { throw TransferError.permission }
            }
            return picture
        }
        return true
    }

    /// Resume only with a freshly loaded ledger for this same TLS identity.
    /// A changed scope, revocation or replacement closes the old connection.
    public func restoreDesktop(pairings fresh: MacPairings) throws {
        guard !stopped, primary.protectedSource != nil, lockedKeys == nil,
              fresh.host == host, let previous = pairings else { throw MacPairings.Failure.changed }
        if let key = allowed, fresh.peer(key)?.display != true || previous.peer(key) != fresh.peer(key) {
            clearAdmission()
            primary.close()
        }
        pairings = fresh
        if let admission { primaryGrant = try? names?.admit(admission.key, control: admission.input) }
        primary.replaceSource(nil)
    }

    private func cancelSecondaryAccess() {
        stopMicrophone()
        stopClipboardSync()
        reviewName = nil
        revokeController()
        clipboardLink?.cancel()
        clipboardLink = nil
        fileNames.clear()
        if let primaryGrant { names?.revoke(primaryGrant); self.primaryGrant = nil }
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        for up in ownership.release() { input(up) }
    }

    /// One-way transition. Unlock must reopen the pairing ledger and
    /// recheck system permissions before any new desktop can be admitted.
    public func lockForStatus() {
        guard !stopped, lockedKeys == nil else { return }
        lockedKeys = Set(pairings?.peers.map(\.id) ?? [])
        if allowDisplay { lockedViewers = Set(pairings?.peers.filter(\.display).map(\.id) ?? []) }
        pairings = nil
        shared = nil
        closeSessions()
    }

    public func stop() {
        stopMicrophone()
        microphone = nil
        guard !stopped else { return }
        stopped = true
        listener.cancel()
        lockedKeys = nil
        lockedViewers.removeAll()
        closeSessions()
    }

    private func closeSessions() {
        revokeClipboard()
        clearAdmission()
        reviewName = nil
        for value in incoming.values {
            value.operation.cancel()
            value.link.cancel()
        }
        revokeController()
        primary.close()
    }
}

private struct MacDeviceExchange {
    let local: PCDeviceKind
    let valid: () -> Bool
    let observed: (PCDeviceKind) -> Void
}

/// ACKs normally move the timeout forward. Keep one sleeping task and recheck
/// the latest absolute deadline when it wakes. Shorter deadlines (for example,
/// a pending desktop handoff) must still preempt the current sleep.
@MainActor
final class MacPeerWatchdog {
    private let onExpiry: () -> Void
    private(set) var task: Task<Void, Never>?
    private var wake: ContinuousClock.Instant?
    private var deadline: ContinuousClock.Instant?

    init(onExpiry: @escaping () -> Void) { self.onExpiry = onExpiry }
    deinit { task?.cancel() }

    func cancel() {
        task?.cancel()
        task = nil
        wake = nil
        deadline = nil
    }

    func arm(until end: ContinuousClock.Instant) {
        deadline = end
        if let wake, wake <= end { return }
        task?.cancel()
        wake = end
        task = Task { [weak self] in
            var next = end
            while !Task.isCancelled {
                do { try await Task.sleep(until: next, clock: .continuous) } catch { return }
                // A cancelled waiter may resume after the next session was armed.
                guard !Task.isCancelled, let self, let deadline = self.deadline else { return }
                if deadline <= .now {
                    self.wake = nil
                    self.deadline = nil
                    self.task = nil
                    self.onExpiry()
                    return
                }
                next = deadline
                self.wake = next
            }
        }
    }
}

/// Each peer owns its own transport, watchdog, rate limit and protocol state. It cannot
/// grant permissions or route file channels. Only the primary receives a capture closure.
@MainActor
private final class MacPeer {
    // Only the first hardware launch in this process incurs the full startup cost.
    // This flag never shares a session, a pixel buffer or a predictor between peers.
    fileprivate static var mayPrepareVideo = true
    private var allowDisplay, allowInput, files, fileBrowser: Bool
    var clipboard: Bool
    private let clipboardCopy: Bool
    private let inputClipboard: () -> MacClipboardAccess?
    private let offersMicrophone: () -> Bool
    private let controllerSize: MacReceiver.ControllerSize?
    private let readCursor: MacReceiver.ReadCursor?
    private let caretSource: () -> MacCaretSource?
    private var caret: MacCaretFeedback?
    private let cadence: MacStreamCadence
    private let capture: MacReceiver.Capture
    private let input: MacReceiver.Input
    private let event: (MacHostEvent) -> Void
    private(set) var active: NWConnection?
    private var inputLink: NWConnection?
    private var exchange: MacDeviceExchange?
    private var remoteKind: PCDeviceKind?
    private var split = MacSplitState()
    private var dictionary = false
    private var regions = false
    private var inputWatch: Task<Void, Never>?
    private var awaitingInputPong = false
    private var inputWindowStart: TimeInterval = 0
    private var inputMessageCount = 0
    private var pending: (UUID, String)?
    private enum Stage { case review, config, stream, controller, closing }
    private var stage = Stage.closing
    private lazy var watchdog = MacPeerWatchdog { [weak self] in self?.close() }
    private var work: Task<Void, Never>?
    private var idleTimer: Task<Void, Never>?
    private var pacingTimer: DispatchSourceTimer?
    private var memoryPressure: DispatchSourceMemoryPressure?
    private var frames = MacFrameWindow()
    private var encoder = MacFrameEncoder()
    private var strategy = PCStrategy.office
    private var metrics = MacHostMetrics(start: 0)
    private var rateKbps: Int { metrics.displayRate.rawValue }
    private var advertisedVideo = false
    private var pendingQuality: (rate: PCDisplayRate, strategy: PCStrategy)?
    private var lastRepairInterruption: TimeInterval?
    private var geometry: (Int, Int)?
    private var capturedSource: MacCaptureGeometry?
    // Replacing an anonymous source (cover, login, desktop) is observable
    // even at the same size. A discarded speculative resize is not.
    private var pendingSourceState = false
    private var waitingScreenSent = false
    private(set) var coverBlocksInput = false
    private var protectedUpdate = false
    private enum Resize: Equatable { case idle, resampling, awaiting(UInt32), awaitingInput(String) }
    private var resize = Resize.idle {
        didSet {
            if resize == .resampling {
                frames.cancelScroll()
                metrics.feedback.discardPending()
                caret?.reset()
            }
        }
    }
    private var waitingForInput: Bool {
        if case .awaitingInput = resize { return true }
        return false
    }
    private var awaitingControllerPong = false
    private let allowDisplayPause: Bool
    private let pauseChanged: (Bool) -> Void
    private var displayPaused = false
    private var pauseWatch: Task<Void, Never>?
    private var awaitingPausePong = false
    private var resumeFence: String?
    private var needsResumeAck = false
    private var inputReadParked = false
    private var windowStart: TimeInterval = 0
    private var messageCount = 0

    init(allowDisplay: Bool, allowInput: Bool, files: Bool, fileBrowser: Bool = false, clipboard: Bool = false,
         clipboardCopy: Bool = false, inputClipboard: @escaping () -> MacClipboardAccess? = { nil },
         offersMicrophone: @escaping () -> Bool = { false },
         cadence: MacStreamCadence = .standard, controllerSize: MacReceiver.ControllerSize?,
         readCursor: MacReceiver.ReadCursor? = nil,
         caretSource: @escaping () -> MacCaretSource? = { nil },
         capture: @escaping MacReceiver.Capture, allowDisplayPause: Bool = false,
         pauseChanged: @escaping (Bool) -> Void = { _ in }, input: @escaping MacReceiver.Input,
         event: @escaping (MacHostEvent) -> Void) {
        self.allowDisplay = allowDisplay
        self.allowInput = allowInput
        self.files = files
        self.fileBrowser = fileBrowser
        self.clipboard = clipboard
        self.clipboardCopy = clipboardCopy
        self.inputClipboard = inputClipboard
        self.offersMicrophone = offersMicrophone
        self.cadence = cadence
        self.controllerSize = controllerSize
        self.readCursor = readCursor
        self.caretSource = caretSource
        self.allowDisplayPause = allowDisplayPause
        self.pauseChanged = pauseChanged
        self.capture = capture
        self.input = input
        self.event = event
    }

    func configureAccess(display: Bool, input: Bool, files: Bool, fileBrowser: Bool, clipboard: Bool) {
        precondition(active == nil)
        self.allowDisplay = display
        self.allowInput = input
        self.files = files
        self.fileBrowser = fileBrowser
        self.clipboard = clipboard && display && input
    }

    private(set) var nameSession: DeviceNameLease?

    private func endNameSession() {
        nameSession?.close()
        nameSession = nil
    }

    var boundDesktopParent: String? { split.boundParent }

    var clipboardDisplay: NWConnection? { clipboard ? controlDisplay : nil }

    var controlDisplay: NWConnection? {
        guard !coverBlocksInput, protectedSource == nil, !displayPaused, !needsResumeAck, allowInput, displayedSize != nil,
              !split.enabled || (split.control && inputLink != nil) else { return nil }
        return active
    }

    var displayedSize: (Int, Int)? {
        stage == .stream && resize == .idle && metrics.firstAckMS != nil ? geometry : nil
    }

    var conflict: PCDesktopConflict? {
        guard active != nil else { return nil }
        switch stage {
        case .review: return .approval
        case .config, .closing: return .transition
        case .stream: return displayPaused ? .paused : .active
        case .controller: return .controller
        }
    }

    var review: (UUID, String)? { stage == .review ? pending : nil }

    private(set) var protectedSource: MacReceiver.Capture?
    var hasDisplay: Bool { active != nil && stage == .stream }
    var configuredForControl: Bool { hasDisplay && allowInput && (!split.enabled || split.control) }
    private var sentLogin: UUID?
    var presentedLogin: UUID? {
        guard protectedSource != nil, !displayPaused, !needsResumeAck, displayedSize != nil else { return nil }
        return sentLogin
    }
    var canWakeFromCover: Bool {
        sentLogin == nil && waitingScreenSent && !displayPaused && !needsResumeAck && displayedSize != nil && frames.count == 0
    }

    func replaceSource(_ source: MacReceiver.Capture?) {
        frames.cancelScroll()
        caret?.reset()
        protectedSource = source
        pendingSourceState = hasDisplay && geometry != nil
        sentLogin = nil
        protectedUpdate = false
        waitingScreenSent = false
        guard hasDisplay, !displayPaused else { return }
        // Cancel suspended sampling and invalidate even a same-size image.
        // The old picture must drain before switching the encoder or input.
        work?.cancel()
        idleTimer?.cancel()
        pacingTimer?.cancel()
        if geometry != nil {
            resize = .resampling
            event(.resizing(true))
        } else {
            // The first encode may already have advanced its private reference
            // surface, even if cancellation prevented any bytes reaching the peer.
            encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy,
                                      dictionary: dictionary, regions: regions, cadence: cadence)
        }
        displayChanged()
        nextFrame()
    }

    func owns(_ link: NWConnection) -> Bool { active === link || inputLink === link }

    func begin(_ link: NWConnection, review: (UUID, String)? = nil, splitSession: String? = nil,
               exchange: MacDeviceExchange? = nil) {
        active = link
        self.exchange = exchange
        remoteKind = nil
        split = MacSplitState(parent: splitSession)
        dictionary = split.enabled && PCTransport.usesDictionary(link)
        regions = dictionary && PCTransport.usesRegions(link)
        pending = review
        stage = review == nil ? .config : .review
        windowStart = ProcessInfo.processInfo.systemUptime
        messageCount = 0
        timeout(review == nil ? 10 : 90)
        read(link, isInput: false)
    }

    // MainActor owns both links. Claim the nonce synchronously so a second
    // handshake cannot replace an attached channel or terminate the first.
    func attach(_ link: NWConnection, parent: String) -> Bool {
        guard allowInput, let main = active, stage == .stream, inputLink == nil,
              split.bind(parent: parent) else { return false }
        inputWatch?.cancel()
        inputLink = link
        awaitingInputPong = false
        inputWindowStart = ProcessInfo.processInfo.systemUptime
        inputMessageCount = 0
        sideMessage("input_ready", to: link)
        read(link, isInput: true)
        inputWatch = Task { [weak self, weak main, weak link] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 10_000_000_000) } catch { return }
                guard let self, let main, let link, self.active === main, self.inputLink === link,
                      self.stage == .stream else { return }
                if self.inputReadParked { continue }  // The desktop has a bounded ACK timeout.
                if self.awaitingInputPong { self.close(); return }
                self.awaitingInputPong = true
                self.sideMessage("ping", to: link)
            }
        }
        return true
    }

    private func sideMessage(_ kind: String, to link: NWConnection, fence: String? = nil) {
        var message = ["type": kind]
        if let fence { message["fence"] = fence }
        sendInputReply(message, to: link)
    }

    private func sendInputReply(_ message: [String: String], to link: NWConnection) {
        guard let data = try? OfficeWire.message(message) else { return close() }
        link.send(content: data, completion: .contentProcessed { [weak self, weak link] error in
            MainActor.assumeIsolated {
                guard let self, let link, self.inputLink === link, error != nil else { return }
                self.close()
            }
        })
    }

    func answer(_ allow: Bool, temporary: Bool = false) {
        pending = nil
        var reply: [String: Any] = ["type": allow ? "paired" : "denied"]
        if allow && temporary { reply["temporary"] = true }
        send(reply, final: true)
    }

    func displayChanged(surface: Bool = false) {
        guard stage == .stream, !displayPaused, !waitingForInput else { return }
        let fresh = surface && protectedSource == nil && !needsResumeAck && resize == .idle && pendingQuality == nil
        let interrupted = frames.noteDisplayChange(at: ProcessInfo.processInfo.systemUptime, surface: fresh,
                                                   waitingForPace: pacingTimer != nil)
        if interrupted && fresh { pacingTimer?.cancel() }
        if protectedSource != nil { protectedUpdate = true }
        if interrupted || protectedUpdate { idleTimer?.cancel() }
    }

    func noteInput(_ input: PCInput, primary: Bool, animated: Bool) {
        let now = ProcessInfo.processInfo.systemUptime
        // Moving the separately drawn cursor does not change desktop pixels. Edits,
        // button transitions and scrolling still take priority over background repair.
        switch input {
        case .move, .relative:
            if !cadence.permitsPointerRepair(rateKbps: rateKbps) { lastRepairInterruption = now }
        default: lastRepairInterruption = now
        }
        if stage == .stream, !displayPaused, resize == .idle {
            // A split key packet can precede the first ACK. Mark interest
            // now, but only an ACK for a later frame can trigger a lookup.
            if primary, !waitingScreenSent, !needsResumeAck, geometry != nil {
                caret?.input(input, after: frames.sequence)
            }
            if frames.noteInput(input, at: now, primary: primary, animated: animated) { idleTimer?.cancel() }
            if metrics.firstAckMS != nil { metrics.feedback.note(input, at: now) }
        }
    }

    func endForResize() {
        guard stage == .config || stage == .controller else { return }
        send(["type": "error", "code": -6], final: true)
    }

    func endForRelease() {
        guard stage == .stream, let link = active else { return }
        var message = ["type": "disconnect"]
        if split.reportsDesktopEnd { message["reason"] = PCDesktopEnd.replaced }
        guard let packet = try? OfficeWire.message(message) else { return close() }
        // Refuse further input immediately. The first completed write must
        // not cancel a pending notice on the other socket. Bound the drain
        // even when a viewer stops reading its media or disappears.
        stage = .closing
        endNameSession()
        timeout(0.8)
        let sent = DispatchGroup()
        for target in [link, inputLink].compactMap({ $0 }) {
            sent.enter()
            target.send(content: packet, completion: .contentProcessed { _ in sent.leave() })
        }
        sent.notify(queue: .main) { [weak self, weak link] in
            guard let self, let link, self.active === link else { return }
            self.close()
        }
    }

    func close() {
        guard let link = active else { return }
        caret?.reset()
        caret = nil
        active = nil
        endNameSession()
        exchange = nil
        remoteKind = nil
        stage = .closing
        let oldInput = inputLink
        inputLink = nil
        split = MacSplitState()
        dictionary = false
        regions = false
        inputWatch?.cancel()
        inputWatch = nil
        awaitingInputPong = false
        oldInput?.cancel()
        link.cancel()
        idleTimer?.cancel()
        idleTimer = nil
        pacingTimer?.cancel()
        pacingTimer = nil
        memoryPressure?.cancel()
        memoryPressure = nil
        work?.cancel()
        work = nil
        watchdog.cancel()
        pauseWatch?.cancel()
        pauseWatch = nil
        displayPaused = false
        needsResumeAck = false
        inputReadParked = false
        resumeFence = nil
        awaitingPausePong = false
        pending = nil
        geometry = nil
        capturedSource = nil
        pendingSourceState = false
        sentLogin = nil
        protectedUpdate = false
        waitingScreenSent = false
        coverBlocksInput = false
        resize = .idle
        awaitingControllerPong = false
        lastRepairInterruption = nil
        frames = MacFrameWindow()
        strategy = .office
        advertisedVideo = false
        pendingQuality = nil
        encoder = MacFrameEncoder()
        metrics = MacHostMetrics(start: 0)
        input(nil)
        event(.disconnected)
    }

    private func timeout(_ seconds: TimeInterval) {
        watchdog.arm(until: .now + .seconds(max(0, seconds)))
    }

    private func send(_ fields: [String: Any], final: Bool = false) {
        guard let data = try? OfficeWire.message(fields) else { return close() }
        if final { stage = .closing; endNameSession() }
        let controllerReady = stage == .controller && fields["type"] as? String == "state"
        active?.send(content: data, completion: .contentProcessed { [weak self, weak link = active] error in
            MainActor.assumeIsolated {
                guard let self, let link, self.active === link else { return }
                if final || error != nil { self.close() }
                else if controllerReady, self.stage == .controller, self.nameSession == nil {
                    self.nameSession = DeviceNameLease()
                }
            }
        })
    }

    private func continueInputRead() {
        guard inputReadParked, let inputLink else { return }
        inputReadParked = false
        read(inputLink, isInput: true)
    }

    private func read(_ link: NWConnection, isInput: Bool) {
        guard owns(link), stage != .closing else { return }
        // The matching pong has drained the entire previous canvas. Newly
        // presented input can beat its ACK on the other socket. Leave the
        // next read pending until the display ACK, or drain it as obsolete
        // on another pause. Never queue application input for replay.
        if isInput, needsResumeAck, !displayPaused {
            inputReadParked = true
            return
        }
        link.receive(minimumIncompleteLength: 5, maximumLength: 5) { [weak self, weak link] data, _, _, _ in
            MainActor.assumeIsolated {
                guard let self, let link, self.owns(link), self.stage != .closing else { return }
                guard let data, let header = try? OfficeWire.header(data), header.kind == .json else {
                    return self.close()
                }
                link.receive(minimumIncompleteLength: header.payloadBytes, maximumLength: header.payloadBytes) {
                    [weak self, weak link] body, _, _, _ in
                    MainActor.assumeIsolated {
                        guard let self, let link, self.owns(link), self.stage != .closing else { return }
                        guard let body, body.count == header.payloadBytes else { return self.close() }
                        do {
                            try self.handle(body, isInput: isInput)
                            self.read(link, isInput: isInput)
                        } catch {
                            if isInput { self.close() }
                            else { self.send(["type": "error", "code": -1], final: true) }
                        }
                    }
                }
            }
        }
    }

    // Optional metadata cannot invalidate the underlying cumulative ACK.
    private struct RefreshHint: Decodable {
        let value: Int?
        init(from decoder: Decoder) throws {
            let raw = try? decoder.singleValueContainer().decode(Int.self)
            value = raw.flatMap { OfficeWire.refreshRange.contains($0) ? $0 : nil }
        }
    }

    private struct Request: Decodable {
        let refresh_us: RefreshHint?
        let type: String
        let sequence: UInt32?
        let x, y, dx, dy, button, vertical, horizontal, code: Int?
        let down, display, adapt, video, input: Bool?
        let text, role, strategy, display_target, video_scale, fence, tile_codec: String?
        let width, height, rate_kbps: Int?
        let device_kind: PCDeviceHint?

        var requestedStrategy: PCStrategy {
            video == true ? PCStrategy(rawValue: strategy ?? "") ?? .office : .office
        }

        func configuration(controller: Bool) throws -> PCDisplayRate {
            guard type == "config", display == !controller, role == (controller ? "controller" : "display"),
                  video != nil, adapt != nil, ["auto", "office", "video"].contains(strategy ?? ""),
                  let rate_kbps, let rate = PCDisplayRate(rawValue: rate_kbps),
                  let width, let height, (1...4096).contains(width), (1...4096).contains(height)
            else { throw MacHostIdentity.Failure.protocolError }
            if controller {
                guard adapt == false, display_target == nil, video_scale == nil else {
                    throw MacHostIdentity.Failure.protocolError
                }
            }
            if let display_target {
                guard display_target == "viewport", adapt == true,
                      min(width, height) >= 600, width * height <= 8_847_360
                else { throw MacHostIdentity.Failure.protocolError }
            }
            return rate
        }
    }

    private func handle(_ data: Data, isInput: Bool) throws {
        let invalid = MacHostIdentity.Failure.protocolError
        let now = ProcessInfo.processInfo.systemUptime
        if isInput {
            if now - inputWindowStart >= 1 { inputWindowStart = now; inputMessageCount = 0 }
            inputMessageCount += 1
            guard inputMessageCount <= 500, stage == .stream else { throw invalid }
        } else {
            if now - windowStart >= 1 { windowStart = now; messageCount = 0 }
            messageCount += 1
            guard messageCount <= 500 else { throw invalid }
        }
        let r = try JSONDecoder().decode(Request.self, from: data)
        // A hint is valid only in the first negotiated primary configuration.
        // Also reject an explicit null key on legacy and subsequent configs.
        if stage != .config || exchange == nil || isInput {
            guard r.device_kind == nil else { throw invalid }
            if r.type == "config", let fields = try JSONSerialization.jsonObject(with: data) as? [String: Any],
               fields.keys.contains("device_kind") { throw invalid }
        }
        guard r.tile_codec == (stage == .config && dictionary ? PCTileCodec.name : nil),
              split.accepts(r.type, fromInput: isInput),
              r.fence == nil || (isInput && r.type == "pong") else { throw invalid }
        switch stage {
        case .config:
            guard exchange?.valid() != false else { return send(["type": "error", "code": -4], final: true) }
            let controller = r.role == "controller"
            let rate = try r.configuration(controller: controller)
            guard split.configure(controller: controller, request: r.input, allowed: allowInput) else { throw invalid }
            remoteKind = r.device_kind?.kind
            if controller {
                guard protectedSource == nil else {
                    return send(["type": "error", "code": -3, "reason": "host_locked"], final: true)
                }
                return startController()
            }
            guard allowDisplay else { throw invalid }
            metrics = MacHostMetrics(start: now, displayRate: rate)
            strategy = MacFrameEncoder.strategy(r.requestedStrategy, rateKbps: rateKbps)
            advertisedVideo = strategy != .office
            encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy, dictionary: dictionary, regions: regions, cadence: cadence)
            frames = MacFrameWindow(rateKbps: rateKbps, pipelineVideo: split.enabled,
                                    pcTiles: dictionary && !regions, cadence: cadence)
            stage = .stream
            let pressure = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical], queue: .main)
            pressure.setEventHandler { [weak self] in
                guard let encoder = self?.encoder else { return }
                Task { await encoder.releaseUnusedSurfaces() }
            }
            memoryPressure = pressure
            pressure.activate()
            timeout(15)
            event(.sharing)
            nextFrame()
        case .stream, .controller:
            if r.type == "stop" { return close() }
            if r.type == PCInputClipboard.write {
                guard isInput, stage == .stream, split.control, let inputLink else { throw invalid }
                let request = try PCInputClipboard.request(data)
                // The signed input parent, displayed canvas and saved grant
                // must all still be valid. A pause can race this packet.
                var result = "denied"
                if clipboardDisplay != nil, let access = inputClipboard() {
                    do {
                        try access.writePlainText(request.value)
                        result = "ok"
                    } catch PCClipboardError.denied { result = "denied" }
                    catch { result = "failed" }
                }
                sendInputReply(["type": PCInputClipboard.reply, "id": request.id.uuidString, "result": result],
                               to: inputLink)
                return
            }
            if r.type == PCDesktopEnd.support {
                guard split.confirmDesktopEnd(data, fromInput: isInput, ready: stage == .stream && geometry != nil)
                else { throw invalid }
                return
            }
            if r.type == "display_pause" {
                guard stage == .stream, allowDisplayPause, geometry != nil, !isInput,
                      !split.control || inputLink != nil else { throw invalid }
                return try changeDisplayPause(PCDisplayPause.value(data))
            }
            if r.type == "pong" {
                if isInput {
                    if let fence = r.fence {
                        if resumeFence == fence, displayPaused {
                            resumeFence = nil
                            return resumeDisplay()
                        }
                        guard resize == .awaitingInput(fence) else { return }
                        resize = .idle
                        if protectedUpdate { idleTimer?.cancel() }
                        event(.resizing(false))
                        nextFrame()
                    } else { awaitingInputPong = false }
                    return
                }
                if displayPaused {
                    if awaitingPausePong && resumeFence == nil {
                        awaitingPausePong = false
                        timeout(PCDisplayPause.idleTimeout)
                    }
                } else if stage == .controller {
                    if awaitingControllerPong {
                        awaitingControllerPong = false
                        timeout(15)
                    }
                } else if frames.idlePong() { timeout(15) }
                return
            }
            // Old input-lane packets may be ordered after the main pause.
            // No frame or input transition can reopen a paused session.
            if displayPaused { return }
            if r.type == "video_error", stage == .stream {
                caret?.reset()
                // Viewers omit the ACK on decode or surface import failure. Send a fresh JPEG even
                // if the desktop has stopped moving, keeping this session on office media.
                guard frames.rejectVideo(at: now) else { return }
                waitingScreenSent = false
                // A rejected replacement will never be acknowledged. Wait for its new JPEG.
                if case .awaiting = resize { resize = .resampling }
                strategy = .office
                encoder = MacFrameEncoder(rateKbps: rateKbps, dictionary: dictionary, regions: regions, cadence: cadence)
                metrics.videoRejected()
                metrics.observe(frames)
                event(.metrics(metrics))
                timeout(15 + frames.remaining(at: now))
                nextFrame()
                return
            }
            if r.type == "config" {
                let rate = try r.configuration(controller: stage == .controller)
                guard split.configure(controller: stage == .controller, request: r.input, allowed: allowInput)
                else { throw invalid }
                // Legacy viewers may still request a display mode. Mac advertises
                // only quality changes and keeps the host's native geometry.
                guard stage == .stream, geometry != nil, r.adapt == false else { return }
                pendingQuality = (rate, r.requestedStrategy)
                nextFrame()
                return
            }
            if r.type == "ack" {
                guard stage == .stream else { throw invalid }
                let hint = offersDisplayPhase ? r.refresh_us?.value : nil
                guard let sent = try frames.acknowledge(r.sequence, at: now, refreshUS: hint) else { return }
                needsResumeAck = false
                continueInputRead()
                if nameSession == nil { nameSession = DeviceNameLease() }
                if case .awaiting(let sequence) = resize, r.sequence == sequence {
                    if let inputLink {
                        // A display ACK cannot order commands on the other TCP stream. Queue a
                        // unique marker behind the old input and ignore plain or stale pongs.
                        let token = UUID().uuidString
                        resize = .awaitingInput(token)
                        sideMessage("ping", to: inputLink, fence: token)
                    } else {
                        resize = .idle
                        event(.resizing(false))
                    }
                }
                // Never extend another frame's life by accepting a partial or repeated ACK.
                if let deadline = frames.ackDeadline { timeout(deadline - now) }
                else { timeout(15 + frames.remaining(at: now)) }
                metrics.observe(frames)
                if metrics.acknowledge(sent: sent, at: now, through: r.sequence) { event(.metrics(metrics)) }
                if let sequence = r.sequence { notePaint(sequence) }
                nextFrame()
                return
            }
            guard let (w, h) = geometry else { throw invalid }
            // Drop late old-canvas events before checking their coordinates against the new size.
            guard allowInput, !needsResumeAck, resize == .idle else {
                if ["move_abs", "pointer_button", "pointer_wheel", "move", "wheel", "button", "key", "text"]
                    .contains(r.type) { return }
                throw invalid
            }
            if stage == .controller {
                guard let size = controllerSize?(), size == (w, h) else {
                    return send(["type": "error", "code": -6], final: true)
                }
            }
            switch r.type {
            case "move_abs", "pointer_button", "pointer_wheel":
                guard let x = r.x, let y = r.y, (0..<w).contains(x), (0..<h).contains(y) else { throw invalid }
                if r.type == "pointer_button" {
                    guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                    input(.click(x, y, b, down))
                } else {
                    if r.type == "pointer_wheel" {
                        guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                              Int16(exactly: h) != nil else { throw invalid }
                        input(.scrollAt(x: x, y: y, vertical: v, horizontal: h))
                    } else { input(.move(x, y)) }
                }
            case "move":
                guard let dx = r.dx, let dy = r.dy, Int16(exactly: dx) != nil,
                      Int16(exactly: dy) != nil else { throw invalid }
                input(.relative(dx, dy))
            case "wheel":
                guard let v = r.vertical, let h = r.horizontal, Int16(exactly: v) != nil,
                      Int16(exactly: h) != nil else { throw invalid }
                input(.scroll(v, h))
            case "button":
                guard let b = r.button, (1...3).contains(b), let down = r.down else { throw invalid }
                input(.button(b, down))
            case "key":
                guard let code = r.code, (0...65535).contains(code), let down = r.down else { throw invalid }
                input(.key(code, down))
            case "text":
                guard let text = r.text else { throw invalid }
                _ = try PCInput.text(text).packet(.desktop)
                input(.text(text))
            default: throw invalid
            }
        case .review, .closing: throw invalid
        }
    }

    private var offersDisplayPhase: Bool {
        advertisedVideo && cadence == .smooth && dictionary && !regions
    }

    private var capabilities: [String] {
        var result = [String]()
        if allowInput && (!split.enabled || split.control) {
            result.append("input")
            if caret != nil { result.append("ime-caret-v1") }
            if split.enabled { result.append("input-v1") }
            if stage == .stream, split.control, offersMicrophone() {
                result.append(PCChannel.microphone.rawValue)
            }
            if stage == .stream { result.append(contentsOf: [PCKeys.fullCapability, PCKeys.regionalCapability]) }
            if stage == .stream && clipboard {
                result.append(contentsOf: ["clipboard-v1", "clipboard-runs-v1"])
                if clipboardCopy { result.append("clipboard-copy-v1") }
                if split.control, let access = inputClipboard() {
                    result.append(PCInputClipboard.capability)
                    if access.sync != nil { result.append(PCChannel.clipboardSync.rawValue) }
                }
            }
        }
        if files { result.append("files-v1") }
        if fileBrowser { result.append("files-v2") }
        if stage == .stream {
            result.append("reconfigure")
            if allowDisplayPause { result.append(PCDisplayPause.capability) }
            if advertisedVideo { result.append("h264") }
            if offersDisplayPhase { result.append(OfficeWire.displayPhaseCapability) }
            result.append(PCDesktopEnd.capability)
        }
        return result
    }

    private func ready(width: Int, height: Int, source: MacCaptureGeometry? = nil) -> Bool {
        guard let current = active else { return false }
        if let exchange, !exchange.valid() {
            send(["type": "error", "code": -4], final: true)
            return false
        }
        split.announce()
        // The device hint only narrows the audience. Authorization always
        // comes from the saved key, negotiated channel and live host scope.
        if let source, remoteKind?.platform == "windows", configuredForControl, !displayPaused,
           protectedSource == nil, caretSource()?.available(source) == true {
            caret = MacCaretFeedback()
        }
        if split.control {
            inputWatch = Task { [weak self, weak link = active] in
                do { try await Task.sleep(nanoseconds: 15_000_000_000) } catch { return }
                guard let self, let link, self.active === link, self.inputLink == nil else { return }
                self.close()
            }
        }
        let codec: PCChannel = split.enabled ? .splitDesktop : .desktop
        var fields: [String: Any] = ["type": "ready", "width": width, "height": height,
                                     "codec": codec.rawValue, "tile": 64, "fps_limit": cadence.rawValue,
                                     "platform": "macos", "capabilities": capabilities]
        if let exchange {
            fields["device_kind"] = exchange.local.rawValue
            self.exchange = nil
            let observed = remoteKind
            remoteKind = nil
            if let observed { exchange.observed(observed) }
        }
        guard active === current else { return false }
        send(fields)
        return active === current
    }

    private func displayStatus(width: Int, height: Int) -> [String: Any] {
        ["type": "status", "role": "display", "width": width, "height": height,
         "rate_kbps": rateKbps, "strategy": strategy.rawValue, "encode_ms": Int(metrics.encodeMS.rounded())]
    }

    private func notePaint(_ sequence: UInt32) {
        guard let caret, let mapping = capturedSource else { return }
        caret.paint(sequence: sequence, geometry: mapping, provider: { [weak self, weak caret] in
            guard let self, let caret, self.caret === caret, self.configuredForControl,
                  !self.displayPaused, self.protectedSource == nil, !self.waitingScreenSent,
                  !self.needsResumeAck, self.resize == .idle, self.capturedSource == mapping,
                  !self.split.enabled || self.inputLink != nil else { return nil }
            return self.caretSource()
        }, send: { [weak self] pixels in
            guard let self, let (width, height) = self.displayedSize else { return }
            var status = self.displayStatus(width: width, height: height)
            status["sequence"] = sequence
            status["caret"] = pixels
            self.send(status)
        })
    }

    private func changeDisplayPause(_ paused: Bool) throws {
        guard let current = active, resumeFence == nil else { throw MacHostIdentity.Failure.protocolError }
        if paused == displayPaused {
            send(["type": "display_paused", "paused": paused])
            return
        }
        if !paused {
            // A primary message cannot order the independent input stream.
            // Complete a fence before opening the new picture to input.
            if let inputLink {
                let token = UUID().uuidString
                resumeFence = token
                timeout(15)
                sideMessage("ping", to: inputLink, fence: token)
            } else { resumeDisplay() }
            return
        }
        displayPaused = true
        caret?.reset()
        sentLogin = nil
        protectedUpdate = false
        waitingScreenSent = false
        needsResumeAck = true
        continueInputRead()
        idleTimer?.cancel()
        pacingTimer?.cancel()
        work?.cancel()
        if resize != .idle {
            resize = .idle
            event(.resizing(false))
        }
        lastRepairInterruption = nil
        metrics.feedback.discardPending()
        frames = MacFrameWindow(rateKbps: rateKbps, sequence: frames.sequence,
                                pipelineVideo: split.enabled, pcTiles: dictionary && !regions, cadence: cadence)
        encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy,
                                  dictionary: dictionary, regions: regions, cadence: cadence,
                                  resumeAckMS: metrics.ackMS)
        pauseChanged(true)
        guard active === current, stage == .stream else { return }
        timeout(PCDisplayPause.idleTimeout)
        send(["type": "display_paused", "paused": true])
        pauseWatch = Task { [weak self, weak current] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(3)) } catch { return }
                guard let self, let current, self.active === current, self.stage == .stream,
                      self.displayPaused else { return }
                self.awaitingPausePong = true
                self.send(["type": "ping"])
            }
        }
    }

    private func resumeDisplay() {
        guard displayPaused, let current = active else { return }
        pauseWatch?.cancel()
        pauseWatch = nil
        awaitingPausePong = false
        displayPaused = false
        pauseChanged(false)
        guard active === current, stage == .stream else { return }
        timeout(15)
        send(["type": "display_paused", "paused": false])
        nextFrame()
    }

    private func startController() {
        guard allowInput, let current = active, let controllerSize, let (width, height) = controllerSize(),
              (1...4096).contains(width), (1...4096).contains(height), width * height <= 8_847_360 else {
            return send(["type": "error", "code": -6], final: true)
        }
        stage = .controller
        geometry = (width, height)
        timeout(15)
        guard ready(width: width, height: height) else { return }
        send(["type": "state", "width": width, "height": height, "display": false,
              "adapted": false, "reason": "disabled"])
        // No capture, frame ACKs or media deadlines on the controller channel.
        work = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 3_000_000_000) } catch { return }
                guard let self, self.active === current, self.stage == .controller else { return }
                guard let size = controllerSize(), size == (width, height) else {
                    return self.send(["type": "error", "code": -6], final: true)
                }
                self.awaitingControllerPong = true
                self.send(["type": "ping"])
            }
        }
        event(.controlling(width: width, height: height))
    }

    // A write completion or a cumulative ACK can free space. Both converge on a single sampler.
    private func pace(_ current: NWConnection, nanoseconds: UInt64) async throws {
        let precise = frames.needsPreciseTimer
        guard precise || frames.waitingForMotionSurface else {
            try await Task.sleep(for: .nanoseconds(nanoseconds), tolerance: .microseconds(500))
            return
        }
        // Single shot on the capture owner's queue. Both expiry and a
        // disconnect go through cancellation, resuming the waiter once.
        // The caller rechecks the deadline, budget and session on wake.
        let timer = DispatchSource.makeTimerSource(flags: precise ? .strict : [], queue: .main)
        pacingTimer = timer
        await withCheckedContinuation { wake in
            timer.setCancelHandler { wake.resume() }
            timer.setEventHandler { [weak self, weak current] in
                guard let self, let current, self.active === current else { return }
                self.pacingTimer?.cancel()
            }
            timer.schedule(deadline: .now() + .nanoseconds(Int(nanoseconds)), leeway: .microseconds(500))
            timer.activate()
        }
        if active === current { pacingTimer = nil }
        try Task.checkCancellation()
    }

    private func nextFrame() {
        guard let current = active, stage == .stream, !displayPaused, !waitingForInput, work == nil, frames.canSample else { return }
        work = Task { [weak self] in
            guard let self else { return }
            // An ACK may arrive while capture or the encoder is suspended. There must
            // only ever be one sampler, including across a rapid disconnect/reconnect.
            defer {
                if self.active === current {
                    self.work = nil
                    // A rapid resume can race cancellation of a suspended capture.
                    if Task.isCancelled && !self.displayPaused { self.nextFrame() }
                }
            }
            do {
                var nextPing = ProcessInfo.processInfo.systemUptime + 3
                while self.active === current, self.stage == .stream, !self.displayPaused, !self.waitingForInput, self.frames.canSample {
                    try Task.checkCancellation()
                    let now = ProcessInfo.processInfo.systemUptime
                    // Coalesce login-window changes. Drain the previous display ACK
                    // and any split input fence before advancing the protected frame.
                    if self.protectedUpdate && self.resize == .idle && self.frames.count == 0 {
                        self.waitingScreenSent = false
                    }
                    if self.waitingScreenSent && self.pendingQuality == nil {
                        guard self.frames.count == 0 else { return self.frames.waitForDrain() }
                        if self.frames.idlePing(at: now) { self.send(["type": "ping"]) }
                        let timer = Task<Void, Never> { try? await Task.sleep(for: .seconds(3)) }
                        self.idleTimer = timer
                        await timer.value
                        guard self.active === current else { return }
                        self.idleTimer = nil
                        continue
                    }
                    let remaining = self.frames.remaining(at: now)
                    if remaining > 0 {
                        if now >= nextPing {
                            self.send(["type": "ping"])
                            nextPing = now + 3
                        }
                        var wait = min(nextPing - now, remaining)
                        if (self.readCursor != nil || self.allowInput), self.displayedSize != nil,
                           let delay = self.frames.cursorDelay(at: now) {
                            if delay == 0 {
                                try await self.sampleFeedback(current, started: now)
                                continue
                            }
                            wait = min(wait, delay)
                        }
                        let nanos = UInt64(wait * 1_000_000_000)
                        if self.frames.idleWait && (self.allowInput || self.cadence == .smooth) {
                            // Only the timer is interruptible. Keep the single capture owner,
                            // including while new input races a disconnect or reconnect.
                            let timer = Task<Void, Never> { try? await Task.sleep(nanoseconds: nanos) }
                            self.idleTimer = timer
                            await timer.value
                            guard self.active === current else { return }
                            self.idleTimer = nil
                        } else if self.split.enabled, !self.frames.idleWait, wait <= 1 / Double(self.cadence.rawValue) {
                            // Limit timer coalescing to active split-frame pacing. Keep
                            // idle polling, long budget waits and legacy links unchanged.
                            try await self.pace(current, nanoseconds: nanos)
                        } else { try await Task.sleep(nanoseconds: nanos) }
                        continue
                    }
                    if let update = self.pendingQuality, let (width, height) = self.geometry {
                        guard self.frames.count == 0 else { return self.frames.waitForDrain() }
                        guard self.frames.changeBudget(update.rate, at: now) else { return }
                        self.pendingQuality = nil
                        self.metrics.displayRate = update.rate
                        let video = self.advertisedVideo && !self.metrics.videoFallback
                        self.strategy = MacFrameEncoder.strategy(video ? update.strategy : .office,
                                                                 rateKbps: self.rateKbps)
                        await self.encoder.reconfigure(rate: update.rate, strategy: self.strategy)
                        guard self.active === current, self.stage == .stream, !Task.isCancelled else { return }
                        self.send(self.displayStatus(width: width, height: height))
                        self.event(.metrics(self.metrics))
                        guard self.active === current, self.stage == .stream else { return }
                    }
                    if !self.waitingScreenSent { try await self.sample(current) }
                    nextPing = ProcessInfo.processInfo.systemUptime + 3
                }
            } catch {
                if !Task.isCancelled && self.active === current { self.close() }
            }
        }
    }

    private func sampleFeedback(_ current: NWConnection, started: TimeInterval) async throws {
        if protectedSource == nil, let readCursor {
            guard let size = displayedSize, let pointer = readCursor() else {
                return frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime)
            }
            guard size == (pointer.width, pointer.height) else {
                // The next full capture may still be waiting on its bitrate budget.
                resize = .resampling
                event(.resizing(true))
                return frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime)
            }
            if allowInput, let limit = frames.beginEditAfterCursor(at: started) {
                return try await sample(current, started: started, editLimit: limit)
            }
            let number = frames.sequence &+ 1
            let owner = encoder
            let packet = try await owner.encodeCursor(pointer, sequence: number)
            guard owner === encoder, !Task.isCancelled, active === current, stage == .stream else { return }
            if let packet {
                let now = ProcessInfo.processInfo.systemUptime
                let report = metrics.record(packet, began: started, captured: started, now: now)
                return try write(packet, to: current, number: number, started: started, now: now,
                                 report: report || metrics.earlyCursorFrames == 1)
            }
        }
        // A stationary cursor leaves room for a pending edit or its one permitted retry.
        if allowInput, let limit = frames.beginEdit(at: started) {
            try await sample(current, started: started, editLimit: limit)
        } else { frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime) }
    }

    private func sample(_ current: NWConnection, started: TimeInterval = ProcessInfo.processInfo.systemUptime,
                        editLimit: Int? = nil) async throws {
        protectedUpdate = false
        let picture = try await (protectedSource ?? capture)()
        let captured = ProcessInfo.processInfo.systemUptime
        try Task.checkCancellation()
        guard active === current, stage == .stream else { return }
        let w = picture.image.width, h = picture.image.height
        if let source = picture.captureGeometry, source.output != CGSize(width: w, height: h) {
            throw PCDecoder.Failure.header
        }
        // A native display mode change can keep every output pixel identical.
        // Still drain stale inputs and obtain a fresh full-frame acknowledgment.
        let sourceChanged = capturedSource != picture.captureGeometry ||
            (geometry != nil && (sentLogin != picture.loginSession || coverBlocksInput != picture.blocksInput))
        if let geometry, geometry != (w, h) || sourceChanged, resize == .idle {
            resize = .resampling
            event(.resizing(true))
        }
        if resize == .resampling {
            // Pause input immediately, but pay for the previous picture before sampling the new size.
            guard editLimit == nil else { return }
            // Never send a stale speculative sample. Even if the size reverts while draining,
            // send a full image so there is a definite ACK to reopen the input path.
            guard frames.count == 0 else { return frames.waitForDrain() }
            encoder = MacFrameEncoder(rateKbps: rateKbps, strategy: strategy, dictionary: dictionary, regions: regions, cadence: cadence)
        }
        let number = frames.sequence &+ 1
        let owner = encoder
        let encoded: MacFrameEncoder.Encoded?
        do {
            let afterScroll = frames.canRepairAfterScroll(at: captured, lastInput: lastRepairInterruption)
            let motion = editLimit == nil && protectedSource == nil && !picture.isWaitingScreen &&
                resize == .idle && !needsResumeAck && frames.expectsMotion(at: started)
            encoded = try await owner.encode(picture, sequence: number, at: captured,
                                             lastInput: lastRepairInterruption, afterScroll: afterScroll,
                                             motionHint: motion,
                                             deltaLimit: editLimit ?? frames.deltaLimit,
                                             videoLimit: frames.videoLimit, earlyEdit: editLimit != nil) { [weak self] in
                guard let self, !Task.isCancelled, self.active === current, self.stage == .stream,
                      !self.displayPaused, self.encoder === owner, self.frames.sequence &+ 1 == number,
                      self.frames.canSample else { return nil }
                // A fully retired group has no videoLimit. Still enforce the byte cap.
                return self.frames.videoLimit ?? (self.frames.count == 0 ? self.frames.byteLimit : nil)
            }
        } catch is MacVideoEncoder.Dropped {
            guard owner === encoder, !Task.isCancelled, active === current, stage == .stream else { return }
            let now = ProcessInfo.processInfo.systemUptime
            _ = try frames.skipped(start: started, now: now, videoDropped: true)
            let report = metrics.record(nil, began: started, captured: captured, now: now, videoDropped: true)
            if report || metrics.skippedVideoFrames == 1 { event(.metrics(metrics)) }
            return
        } catch is MacFrameEncoder.NeedsDrain {
            guard owner === encoder, !Task.isCancelled, active === current, stage == .stream else { return }
            if editLimit != nil {
                frames.deferLargeEdit()
                return frames.cursorUnchanged(at: ProcessInfo.processInfo.systemUptime)
            }
            frames.waitForDrain()
            return
        }
        // A video_error may replace the encoder while a speculative encode is suspended.
        guard owner === encoder, !Task.isCancelled, active === current, stage == .stream else { return }
        let now = ProcessInfo.processInfo.systemUptime
        if editLimit != nil, encoded == nil { return frames.cursorUnchanged(at: now) }
        let report = metrics.record(encoded, began: started, captured: captured, now: now)
        guard let encoded else {
            if protectedSource != nil { waitingScreenSent = true }
            if try frames.skipped(start: started, now: now) { send(["type": "ping"]) }
            if report { event(.metrics(metrics)) }
            if Self.mayPrepareVideo, frames.canPrepareFirstMotion(at: now), metrics.firstAckMS != nil,
               lastRepairInterruption.map({ now - $0 >= 0.150 }) ?? true,
               allowInput, split.enabled, split.control, inputLink != nil, dictionary, !regions,
               strategy == .auto, cadence == .smooth, rateKbps >= 4096,
               protectedSource == nil, picture.loginSession == nil, !picture.isWaitingScreen, !picture.blocksInput,
               resize == .idle, !needsResumeAck, pendingQuality == nil, !displayPaused,
               ProcessInfo.processInfo.thermalState == .nominal, !ProcessInfo.processInfo.isLowPowerModeEnabled {
                Self.mayPrepareVideo = false
                _ = await owner.prepareFirstMotion(at: now)
            }
            return
        }

        if encoded.isVideo { Self.mayPrepareVideo = false }
        if geometry == nil, !ready(width: w, height: h, source: picture.captureGeometry) { return }
        // Resampling always requires a fresh full frame and ACK. Only announce
        // a new media state for a published change or an explicit replacement.
        if geometry?.0 != w || geometry?.1 != h || sourceChanged || pendingSourceState {
            pendingSourceState = false
            capturedSource = picture.captureGeometry
            geometry = (w, h)
            send(["type": "state", "width": w, "height": h, "display": true,
                  "adapted": false, "reason": "disabled"])
        }
        sentLogin = protectedSource == nil ? nil : picture.loginSession
        coverBlocksInput = picture.blocksInput
        waitingScreenSent = protectedSource != nil || picture.isWaitingScreen
        #if HANDY_VIDEO_TIMING
        picture.submitted?(number, encoded)
        #endif
        try write(encoded, to: current, number: number, started: started, now: now,
                  report: report || (encoded.early == .edit && metrics.earlyEditFrames == 1))
    }

    private func write(_ encoded: MacFrameEncoder.Encoded, to current: NWConnection, number: UInt32,
                       started: TimeInterval, now: TimeInterval, report: Bool) throws {
        if encoded.videoFailed { strategy = .office }
        try frames.sent(start: started, now: now, bytes: encoded.wire.count, delta: encoded.isDelta,
                        video: encoded.isVideo, early: encoded.early)
        metrics.feedback.frame(number, began: started, cursorOnly: encoded.cursorOnly, repair: encoded.isRepair)
        if resize == .resampling { resize = .awaiting(number) }
        // A full window stops sampling, so publish a new peak even before the next one-second sample.
        let newPeak = frames.count > metrics.peakPendingFrames
        metrics.observe(frames)
        if frames.count == 1 { timeout(15) }
        #if HANDY_VIDEO_TIMING
        let processed = encoded.processed
        #endif
        current.send(content: encoded.wire, completion: .contentProcessed { [weak self, weak current] error in
            MainActor.assumeIsolated {
                guard let self, let current, self.active === current, self.stage == .stream else { return }
                if error != nil { return self.close() }
                #if HANDY_VIDEO_TIMING
                processed?(number)
                #endif
                if self.frames.written(number) { self.nextFrame() }
            }
        })
        if frames.mediaPing(at: now) { send(["type": "ping"]) }
        if report || newPeak { event(.metrics(metrics)) }
    }
}
#endif
