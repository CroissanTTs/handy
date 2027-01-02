#if os(macOS)
import CoreAudio
import Foundation
import Security

/// Only the built-in Core Audio implementation is constructible outside this module.
public final class MacMicDevice: Sendable {
    let open: @Sendable () throws -> MacMicOutput
    init(_ open: @escaping @Sendable () throws -> MacMicOutput) { self.open = open }
}

protocol MacMicOutput: AnyObject, Sendable {
    func begin() throws
    func append(_ pcm: [Float]) throws
    func end()
}

enum MacMicPacket {
    enum Operation: UInt8 { case begin = 1, samples, end }

    static func make(_ operation: Operation, id: UUID, samples: [Float] = []) throws -> Data {
        guard samples.count == (operation == .samples ? PCMicWire.samples : 0),
              samples.allSatisfy({ $0.isFinite }) else { throw PCMicWire.Failure.invalid }
        var data = Data(capacity: 17 + samples.count * 4)
        data.append(operation.rawValue)
        withUnsafeBytes(of: id.uuid) { data.append(contentsOf: $0) }
        samples.withUnsafeBytes { data.append(contentsOf: $0) } // local native Float32
        return data
    }
}

extension MacMicDevice {
    private static let bundleID = "org.lanremote.handy.microphone"
    private static let installed = URL(fileURLWithPath: "/Library/Audio/Plug-Ins/HAL/HandyMicrophone.driver")
    private static let system = AudioObjectID(kAudioObjectSystemObject)
    private static let uid = "org.lanremote.handy.microphone.v1"
    private static let ingress: UInt32 = 0x686d7631 // hmv1

    public enum Availability: Sendable {
        case missing, invalidSignature, notLoaded, unavailable, ready(MacMicDevice)
    }

    /// Check the write authorization as well as enumeration. Never inject a test sound.
    func probe() -> Availability {
        do {
            let sink = try open()
            try sink.begin()
            sink.end()
            return .ready(self)
        } catch { return .unavailable }
    }

    /// Probe only on the receiving Mac when the owner requests the optional input.
    public static func discover() async -> Availability {
        guard FileManager.default.fileExists(atPath: installed.path) else { return .missing }
        guard trustedInstallation() else { return .invalidSignature }
        guard let id = resolve() else { return .notLoaded }
        let device = MacMicDevice {
            guard trustedInstallation(), resolve() == id else { throw PCMicWire.Failure.unavailable }
            return MacMicHAL(device: id, selector: ingress)
        }
        return device.probe()
    }

    static func isLoopbackInput() -> Bool {
        guard let current = object(system, kAudioHardwarePropertyDefaultInputDevice) else { return true }
        return current == object(system, kAudioHardwarePropertyTranslateUIDToDevice, qualifier: uid)
    }

    private static func resolve() -> AudioObjectID? {
        guard let owner = object(system, kAudioHardwarePropertyTranslateBundleIDToPlugIn, qualifier: bundleID),
              let id = object(system, kAudioHardwarePropertyTranslateUIDToDevice, qualifier: uid),
              object(id, kAudioObjectPropertyOwner) == owner,
              object(id, kAudioDevicePropertyDeviceIsAlive) == 1 else { return nil }
        var address = AudioObjectPropertyAddress(mSelector: ingress, mScope: kAudioObjectPropertyScopeGlobal,
                                                 mElement: kAudioObjectPropertyElementMain)
        var writable = DarwinBoolean(false)
        guard AudioObjectHasProperty(id, &address),
              AudioObjectIsPropertySettable(id, &address, &writable) == noErr, writable.boolValue else { return nil }
        return id
    }

    private static func object(_ owner: AudioObjectID, _ selector: UInt32, qualifier: String? = nil) -> UInt32? {
        var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                                 mElement: kAudioObjectPropertyElementMain)
        var result: UInt32 = 0
        let bytes = UInt32(MemoryLayout<UInt32>.size)
        var size = bytes
        let status: OSStatus
        if let qualifier {
            let value = qualifier as CFString
            status = withExtendedLifetime(value) {
                var ptr = Unmanaged.passUnretained(value).toOpaque()
                return AudioObjectGetPropertyData(owner, &address, UInt32(MemoryLayout.size(ofValue: ptr)),
                                                  &ptr, &size, &result)
            }
        } else {
            status = AudioObjectGetPropertyData(owner, &address, 0, nil, &size, &result)
        }
        return status == noErr && size == bytes && result != 0 ? result : nil
    }

    private static func trustedInstallation() -> Bool {
        let flags = SecCSFlags(rawValue: 0)
        var own: SecCode?, app: SecStaticCode?, driver: SecStaticCode?, info: CFDictionary?
        var requirement: SecRequirement?
        guard installed.resolvingSymlinksInPath().standardizedFileURL.path == installed.path,
              SecCodeCopySelf(flags, &own) == errSecSuccess, let own,
              SecCodeCopyStaticCode(own, flags, &app) == errSecSuccess, let app,
              SecCodeCopySigningInformation(app, SecCSFlags(rawValue: kSecCSSigningInformation),
                                            &info) == errSecSuccess,
              let team = (info as? [String: Any])?[kSecCodeInfoTeamIdentifier as String] as? String,
              team.range(of: "^[A-Z0-9]{10}$", options: .regularExpression) != nil,
              SecStaticCodeCreateWithPath(installed as CFURL, flags, &driver) == errSecSuccess,
              let driver else { return false }
        let rule = "anchor apple generic and identifier \"\(bundleID)\" and certificate leaf[subject.OU] = \"\(team)\""
        return SecRequirementCreateWithString(rule as CFString, flags, &requirement) == errSecSuccess &&
            requirement != nil && SecStaticCodeCheckValidity(driver, flags, requirement) == errSecSuccess
    }
}

/// Confined to MacMicWriter. Never opens an output or changes the system input selection.
private final class MacMicHAL: MacMicOutput, Sendable {
    let device: AudioObjectID
    let selector: UInt32
    let id = UUID()

    init(device: AudioObjectID, selector: UInt32) {
        self.device = device
        self.selector = selector
    }

    func begin() throws { try send(.begin) }
    func append(_ pcm: [Float]) throws { try send(.samples, pcm) }
    func end() { try? send(.end) }

    private func send(_ operation: MacMicPacket.Operation, _ samples: [Float] = []) throws {
        let data = try MacMicPacket.make(operation, id: id, samples: samples) as CFData
        var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                                 mElement: kAudioObjectPropertyElementMain)
        let status = withExtendedLifetime(data) {
            var ptr = Unmanaged.passUnretained(data).toOpaque()
            return AudioObjectSetPropertyData(device, &address, 0, nil, UInt32(MemoryLayout.size(ofValue: ptr)), &ptr)
        }
        guard status == noErr else { throw PCMicWire.Failure.unavailable }
    }
}
#endif
