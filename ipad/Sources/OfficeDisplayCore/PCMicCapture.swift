import AVFoundation
#if os(iOS)
import UIKit
#elseif os(macOS)
import AppKit
#endif

extension PCConnection {
    /// Must be called by an explicit user action for the selected, already displayed desktop.
    @discardableResult
    public func startMicrophone() -> Bool { startMicrophone(PCMicPhysicalInput()) }
}

/// Local speech-to-text never uses this input. No tap, engine, audio session or permission
/// prompt is created on connection, capability discovery or foreground restoration.
@MainActor
private final class PCMicPhysicalInput: PCMicInput {
    private var engine: AVAudioEngine?
    private var notifications = [(NotificationCenter, NSObjectProtocol)]()
    #if os(iOS)
    private var saved: (AVAudioSession.Category, AVAudioSession.Mode, AVAudioSession.CategoryOptions)?
    #endif

    func authorize() async throws {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return
        case .notDetermined:
            guard await AVCaptureDevice.requestAccess(for: .audio) else { throw PCMicPermission.denied }
        default: throw PCMicPermission.denied
        }
    }

    func start(into buffer: PCMicBuffer, interrupted: @escaping () -> Void) throws {
        guard engine == nil, AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            throw PCMicPermission.denied
        }
        #if os(iOS)
        guard UIApplication.shared.applicationState == .active else { throw PCMicWire.Failure.unavailable }
        let session = AVAudioSession.sharedInstance()
        saved = (session.category, session.mode, session.categoryOptions)
        #if compiler(>=6.2)
        let headset = AVAudioSession.CategoryOptions.allowBluetoothHFP
        #else
        let headset = AVAudioSession.CategoryOptions.allowBluetooth
        #endif
        try session.setCategory(.playAndRecord, mode: .measurement, options: [.mixWithOthers, headset])
        try session.setActive(true)
        guard session.isInputAvailable else { throw PCMicWire.Failure.unavailable }
        #elseif os(macOS)
        guard NSApplication.shared.isActive, !MacMicDevice.isLoopbackInput() else {
            throw PCMicWire.Failure.unavailable
        }
        #endif

        let engine = AVAudioEngine()
        self.engine = engine
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.commonFormat == .pcmFormatFloat32, !format.isInterleaved,
              input.inputFormat(forBus: 0).sampleRate > 0 else { throw PCMicWire.Failure.unavailable }
        try buffer.configure(rate: format.sampleRate)
        let sink = Self.makeSink(buffer)
        engine.attach(sink)
        engine.connect(input, to: sink, format: format)
        engine.prepare()
        try engine.start()

        func observe(_ name: Notification.Name, object: AnyObject? = nil, center: NotificationCenter = .default) {
            let token = center.addObserver(forName: name, object: object, queue: .main) { _ in interrupted() }
            notifications.append((center, token))
        }
        observe(.AVAudioEngineConfigurationChange, object: engine)
        #if os(iOS)
        observe(AVAudioSession.interruptionNotification)
        observe(AVAudioSession.routeChangeNotification)
        observe(AVAudioSession.mediaServicesWereLostNotification)
        observe(UIApplication.willResignActiveNotification)
        #elseif os(macOS)
        observe(NSApplication.didResignActiveNotification)
        observe(NSWorkspace.willSleepNotification, center: NSWorkspace.shared.notificationCenter)
        observe(NSWorkspace.screensDidSleepNotification, center: NSWorkspace.shared.notificationCenter)
        observe(NSWorkspace.sessionDidResignActiveNotification, center: NSWorkspace.shared.notificationCenter)
        #endif
    }

    // Match the hardware format, use its first mono channel and move conversion off the audio thread.
    private nonisolated static func makeSink(_ buffer: PCMicBuffer) -> AVAudioSinkNode {
        AVAudioSinkNode { _, frames, data in
            guard frames > 0, data.pointee.mNumberBuffers > 0 else { return noErr }
            let channel = data.pointee.mBuffers
            guard channel.mNumberChannels == 1, let base = channel.mData,
                  Int(channel.mDataByteSize) >= Int(frames) * MemoryLayout<Float>.stride else { return noErr }
            buffer.append(UnsafeBufferPointer(start: base.assumingMemoryBound(to: Float.self), count: Int(frames)))
            return noErr
        }
    }

    func stop() {
        notifications.forEach { $0.0.removeObserver($0.1) }
        notifications.removeAll()
        engine?.stop()
        engine = nil
        #if os(iOS)
        if let (category, mode, options) = saved {
            saved = nil
            let session = AVAudioSession.sharedInstance()
            try? session.setActive(false, options: .notifyOthersOnDeactivation)
            try? session.setCategory(category, mode: mode, options: options)
        }
        #endif
    }
}
