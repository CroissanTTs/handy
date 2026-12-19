import XCTest
@testable import OfficeDisplayCore

final class PCDeviceKindTests: XCTestCase {
    func testPairedRowsMigrateExactLinksOnlyAndForgetPermanently() throws {
        let suite = "HandyPairedLooks." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let hosts = ["192.0.2.25", "192.0.2.26", "192.0.2.27", "192.0.2.28"]
        let mac = String(repeating: "b", count: 64), pc = String(repeating: "c", count: 64)
        let db = PCDeviceArtwork(defaults: defaults)
        db.update(.host(mac), kind: .pro)
        db.update(.host(pc), kind: .tower)
        db.choose(PCDeviceLook(.air, finish: .sky), for: .host(mac))
        db.choose(PCDeviceLook(.imac), for: .host(pc))
        var ledger = DeviceNameLedger()
        ledger.remember(hosts[0], as: "host:" + mac)
        ledger.remember(hosts[1], as: "host:" + pc)
        ledger.remember(hosts[2], as: "pc:" + mac)
        let legacy = try PropertyListEncoder().encode(ledger)
        let expected = [hosts[0]: PCDeviceLook(.air, finish: .sky), hosts[1]: PCDeviceLook(.tower)]
        XCTAssertEqual(db.pairedLooks(for: hosts, legacyNames: legacy), expected)
        XCTAssertEqual(defaults.dictionary(forKey: PCDeviceArtwork.pairedKey) as? [String: String],
                       expected.mapValues(\.asset))
        XCTAssertEqual(db.pairedLooks(for: hosts, legacyNames: nil, updating: (hosts[0], nil)),
                       [hosts[1]: PCDeviceLook(.tower)])
        let next = PCDeviceArtwork(defaults: defaults)
        XCTAssertTrue(next.pairedLooks(for: [], legacyNames: nil).isEmpty)
        XCTAssertTrue(next.pairedLooks(for: hosts, legacyNames: legacy).isEmpty)
        XCTAssertEqual(next.pairedLooks(for: hosts, legacyNames: nil, updating: (hosts[1], PCDeviceLook(.pro))),
                       [hosts[1]: PCDeviceLook(.pro)])
        defaults.set([hosts[0]: "ipad", hosts[1]: "bad", hosts[2]: "mini", "extra.invalid": "pro"],
                     forKey: PCDeviceArtwork.pairedKey)
        XCTAssertEqual(next.pairedLooks(for: hosts, legacyNames: nil), [hosts[2]: PCDeviceLook(.mini)])
        defaults.removeObject(forKey: PCDeviceArtwork.pairedKey)
        XCTAssertTrue(next.pairedLooks(for: hosts, legacyNames: Data([0xff])).isEmpty)
    }

    func testArtworkCatalogAndLocalColorNeverAffectAutomaticIdentification() throws {
        var assets = Set<String>()
        for model in PCDeviceKind.allCases {
            for finish in model.finishes {
                let value = PCDeviceLook(model, finish: finish)
                XCTAssertEqual(PCDeviceLook(asset: value.asset), value)
                XCTAssertTrue(assets.insert(value.asset).inserted)
            }
        }
        XCTAssertEqual(assets.count, 57)
        for path in ["", "unknown", "pro--graphite", "ipad--sky", "air--../iphone", "mac.png"] {
            XCTAssertNil(PCDeviceLook(asset: path))
        }
        let suite = "HandyManualLookTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let key = String(repeating: "c", count: 64), other = String(repeating: "d", count: 64)
        let db = PCDeviceArtwork(defaults: defaults)
        let phone = PCDeviceLook(.iphone, finish: .silver), display = PCDeviceLook(.imac, finish: .orange)
        db.update(.host(key), kind: .pro)
        db.choose(phone, for: .host(key))
        XCTAssertNil(db.choice(for: .host(key)))
        db.choose(display, for: .host(key))
        db.choose(phone, for: .controller(key))
        XCTAssertEqual(db.choice(for: .host(key)), display)
        XCTAssertEqual(PCDeviceArtwork(defaults: defaults).choice(for: .controller(key)), phone)
        XCTAssertNil(db.choice(for: .host(other)))
        XCTAssertNil(db.choice(for: .controller(other)))
        XCTAssertEqual(db.update(.host(key), kind: .mac), .pro)
        XCTAssertEqual(db.kind(for: .host(key)), .pro)
        db.choose(nil, for: .host(key))
        XCTAssertNil(db.choice(for: .host(key)))
        XCTAssertEqual(db.kind(for: .host(key)), .pro)
        db.clear()
        XCTAssertEqual(db.choice(for: .controller(key)), phone)
        db.choose(nil, for: .controller(key))
        XCTAssertNil(defaults.data(forKey: PCDeviceArtwork.manualKey))
    }

    func testDeviceHintOffersAreForTheVerifiedPrimaryChannelOnly() {
        let dict = "handy-pc-tiles-hints-v1", split = "handy-pc-hints-v1", v3 = "handy-hints-v1"
        XCTAssertEqual(PCTransport.protocols(split: true, dictionary: true, hints: true),
                       [dict, "handy-pc-tiles-v1", split, "handy-pc-v4", v3])
        XCTAssertEqual(PCTransport.protocols(split: true, dictionary: false, hints: true),
                       [split, "handy-pc-v4", v3])
        XCTAssertEqual(PCTransport.protocols(split: false, dictionary: false, hints: true), [v3])
        XCTAssertEqual(PCTransport.protocols(split: true, dictionary: true, hints: false),
                       ["handy-pc-tiles-v1", "handy-pc-v4"])
        XCTAssertEqual(PCTransport.protocols(split: true, dictionary: false, hints: false), ["handy-pc-v4"])
        XCTAssertEqual(PCTransport.protocols(split: false, dictionary: true, hints: false), [])
        for name in [dict, split, v3] {
            for channel in [PCChannel.files, .fileBrowser, .pair, .clipboard, .splitInput, .desktop, .splitDesktop] {
                XCTAssertEqual(PCTransport.validHintChannel(channel, selected: name),
                               channel == (name == v3 ? .desktop : .splitDesktop))
            }
        }
    }

    func testOnlyTheFirstConfigAddsTheKindAndKeepsDictionaryAndInput() throws {
        for mode in PCMode.allCases {
            for split in mode.displays ? [true, false] : [false] {
                for dictionary in split ? [true, false] : [false] {
                    let legacy = try mode.configuration(.auto, split: split, dictionary: dictionary)
                    let optedIn = try mode.configuration(.auto, split: split, dictionary: dictionary, deviceKind: .ipad)
                    func config(_ data: Data) throws -> [String: Any] {
                        XCTAssertEqual(try OfficeWire.header(data.prefix(5)).payloadBytes, data.count - 5)
                        return try XCTUnwrap(JSONSerialization.jsonObject(with: data.dropFirst(5)) as? [String: Any])
                    }
                    var additional = try config(optedIn)
                    XCTAssertEqual(additional.removeValue(forKey: "device_kind") as? String, "ipad")
                    XCTAssertEqual(try config(legacy) as NSDictionary, additional as NSDictionary)
                    XCTAssertNil(try config(legacy)["device_kind"])
                }
            }
        }
    }

    func testUnsupportedHintValuesNeverRejectAnOtherwiseValidReady() throws {
        struct Wrapper: Decodable { let device_kind: PCDeviceHint? }
        for value in ["false", "null", "12", "[]", "{}", "\"Mac17,5\"", "\"iPad\""] {
            let json = Data("{\"device_kind\":\(value)}".utf8)
            XCTAssertNil(try JSONDecoder().decode(Wrapper.self, from: json).device_kind?.kind)
        }
        let data = Data("{\"device_kind\":\"imac\"}".utf8)
        XCTAssertEqual(try JSONDecoder().decode(Wrapper.self, from: data).device_kind?.kind, .imac)
    }

    func testHardwareLookupIsLocalExactAndIndependentOfWindowSize() {
        for (name, value) in ["Mac17,5": "neo", "Mac14,8": "macpro", "Mac16,6": "pro",
                              "Mac16,3": "imac", "Mac14,3": "mini", "Mac13,1": "macstudio",
                              "MacBookAir10,1": "air", "MacBookPro1,99": "pro", "MacBook10,1": "book",
                              "iMacPro1,1": "imacpro", "Macmini3,4": "mini", "MacPro99,2": "macpro"] {
            XCTAssertEqual(PCDeviceKind.mac(model: name).rawValue, value)
        }
        for code in ["Mac17,50", "Mac99,1", "MacBookPro03,1", "MacBook0,2", "iMacPro1,0", "Macmini3,100",
                     "iMac1,2x", "iMac1,02", "MACBOOKPRO1,2", "iMac1,2\n", "iMac１,2", "", "Mac17,5/"] {
            XCTAssertEqual(PCDeviceKind.mac(model: code), .mac)
        }
        XCTAssertEqual(PCDeviceKind.allCases.count, 25)
        XCTAssertNil(PCDeviceKind(rawValue: "unknown"))
    }

    func testHostFallbackCannotClaimAnotherPlatformOrAFeature() throws {
        for (platform, raw, expected) in [("windows", "ipad", "pc"), ("macos", "tower", "mac"),
                                          ("windows", "laptop", "laptop"), ("macos", "neo", "neo"),
                                          ("macos", "anything", "mac"), ("windows", "server", "server")] {
            let profile = try PCFeatures(platform: platform, capabilities: [], deviceKind: PCDeviceKind(rawValue: raw))
            XCTAssertEqual(profile.hostKind?.rawValue, expected)
            XCTAssertFalse(profile.input || profile.files || profile.canChangeStrategy)
        }
        XCTAssertNil(try PCFeatures(platform: nil, capabilities: [], deviceKind: .pc).hostKind)
        XCTAssertNil(try PCFeatures(platform: "other", capabilities: [], deviceKind: .air).hostKind)
    }

    func testOnlyVerifiedIdentityCanRetainARecognizedKind() throws {
        let defaults = try XCTUnwrap(UserDefaults(suiteName: "HandyArtworkTests." + UUID().uuidString))
        let db = PCDeviceArtwork(defaults: defaults)
        let a = String(repeating: "a", count: 64), b = String(repeating: "b", count: 64)
        defer { db.clear() }
        XCTAssertEqual(db.update(.host(a), kind: .air), .air)
        XCTAssertEqual(db.update(.host(a), kind: .mac), .air)
        XCTAssertNil(db.kind(for: .host(b)))
        XCTAssertNil(db.kind(for: .controller(a)))
        XCTAssertEqual(db.update(.controller(a), kind: .ipad), .ipad)
        XCTAssertEqual(db.update(.host(a), kind: .pc), .pc)
        XCTAssertEqual(db.update(.host(a), kind: .tower), .tower)
        XCTAssertEqual(db.update(.host(a), kind: .pc), .tower)
        XCTAssertEqual(PCDeviceArtwork(defaults: defaults).kind(for: .controller(a)), .ipad)
        XCTAssertNil(db.update(.host(b), kind: .iphone))
        for key in ["", "peer", a.uppercased(), a + "a", String(a.dropFirst())] {
            XCTAssertNil(db.update(.host(key), kind: .pro))
        }
        db.clear()
        XCTAssertNil(db.kind(for: .host(a)))
        XCTAssertNil(db.kind(for: .controller(a)))
    }

    func testCorruptAndOversizeArtworkCannotAffectTheConnection() throws {
        let suite = "HandyArtworkTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let key = String(repeating: "0", count: 64)
        for bad in [Data("not-json".utf8), Data(count: 32769),
                    try JSONEncoder().encode(["host:" + key: "ipad"])] {
            defaults.set(bad, forKey: PCDeviceArtwork.key)
            let db = PCDeviceArtwork(defaults: defaults)
            XCTAssertNil(db.kind(for: .host(key)))
            XCTAssertEqual(db.update(.host(key), kind: .imac), .imac)
        }
        let db = PCDeviceArtwork(defaults: defaults)
        for i in 1...265 {
            XCTAssertEqual(db.update(.host(String(format: "%064x", i)), kind: .air), .air)
        }
        let stored = try XCTUnwrap(defaults.data(forKey: PCDeviceArtwork.key))
        XCTAssertLessThanOrEqual(stored.count, 32768)
        XCTAssertEqual(try JSONDecoder().decode([String: String].self, from: stored).count, 256)
    }
}
