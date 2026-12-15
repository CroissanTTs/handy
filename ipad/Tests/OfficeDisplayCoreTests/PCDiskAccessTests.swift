import CryptoKit
import XCTest
@testable import OfficeDisplayCore

final class PCDiskAccessTests: XCTestCase {
    private func packet(_ result: String, _ write: Bool) throws -> Data {
        try JSONSerialization.data(withJSONObject: ["type": "access", "result": result, "writable": write])
    }

    func testCanOnlyAskForAReviewWithoutChoosingScopeDurationOrTarget() throws {
        for write in [false, true] {
            let request = try PCDiskReview.request(writable: write)
            let header = try OfficeWire.header(request.prefix(5))
            XCTAssertEqual(header.kind, .json)
            XCTAssertEqual(header.payloadBytes, request.count - 5)
            let body = try JSONSerialization.jsonObject(with: request.dropFirst(5)) as? NSDictionary
            XCTAssertEqual(body, ["type": "request_access", "writable": write])
        }
    }

    func testWaitingAndImmediateAccessHaveTheSameTerminalRules() throws {
        for (value, expected) in [("busy", PCDiskAccess.busy), ("expired", .expired), ("denied", .denied),
                                  ("granted", .granted(writable: false))] {
            var request = PCDiskReview(writable: true, alreadyWritable: false)
            XCTAssertNil(try request.accept(Data(#"{"type":"waiting"}"#.utf8)))
            XCTAssertEqual(try request.accept(packet(value, false)), expected)
            XCTAssertThrowsError(try request.accept(packet("granted", true)))
        }
        for (ask, existing) in [(false, true), (true, false), (true, true)] {
            var request = PCDiskReview(writable: ask, alreadyWritable: existing)
            XCTAssertEqual(try request.accept(packet("granted", true)), .granted(writable: true))
        }
    }

    func testInvalidResponsesCannotIncreasePrivileges() throws {
        for value in [
            #"{"type":"access","result":"granted","writable":true}"#,
            #"{"type":"access","result":"granted","writable":0}"#,
            #"{"type":"access","result":"granted","writable":"false"}"#,
            #"{"type":"access","result":"granted","writable":false,"seconds":120}"#,
            #"{"type":"access","result":"granted"}"#,
            #"{"type":"access","result":"auto","writable":false}"#,
            #"{"type":"waiting","writable":true}"#,
            #"{"type":"root","id":"C"}"#,
            #"{"type":"error","code":-7,"message":"invalid_request","result":"granted"}"#
        ] {
            var review = PCDiskReview(writable: false, alreadyWritable: false)
            XCTAssertThrowsError(try review.accept(Data(value.utf8))) {
                XCTAssertEqual($0 as? TransferError, .protocolViolation)
            }
        }
        for result in ["denied", "busy", "expired"] {
            var review = PCDiskReview(writable: true, alreadyWritable: false)
            XCTAssertThrowsError(try review.accept(packet(result, true)))
        }
    }

    func testUnknownOperationIsDistinctFromRevocationAndWaitingCannotExtendTheDeadline() throws {
        var unsupported = PCDiskReview(writable: false, alreadyWritable: false)
        XCTAssertEqual(try unsupported.accept(Data(#"{"type":"error","code":-7,"message":"invalid_request"}"#.utf8)),
                       .unsupported)
        for code in [-2, -4] {
            let failure = try JSONSerialization.data(withJSONObject: ["type": "error", "code": code])
            var denied = PCDiskReview(writable: true, alreadyWritable: false)
            XCTAssertThrowsError(try denied.accept(failure)) { XCTAssertEqual($0 as? TransferError, .permission) }
        }
        let start = DispatchTime.now()
        var pending = PCDiskReview(writable: true, alreadyWritable: false, now: start)
        let waiting = Data(#"{"type":"waiting"}"#.utf8)
        for t in stride(from: 0, through: 60, by: 2) {
            XCTAssertNil(try pending.accept(waiting, at: start + .seconds(t)))
        }
        XCTAssertEqual(pending.deadline, start + .seconds(65))
        XCTAssertThrowsError(try pending.accept(packet("granted", true), at: start + .seconds(65))) {
            XCTAssertEqual($0 as? TransferError, .timeout)
        }
        var flood = PCDiskReview(writable: false, alreadyWritable: false)
        for _ in 1..<120 { XCTAssertNil(try flood.accept(waiting)) }
        XCTAssertThrowsError(try flood.accept(waiting)) { XCTAssertEqual($0 as? TransferError, .timeout) }
    }

    func testLegacyCannotRequestDeviceAccess() async throws {
        let legacy = PCFiles(host: "127.0.0.1", pin: "", identity: .init(), port: 0, browser: false)
        do {
            _ = try await legacy.requestDiskAccess(writable: true)
            XCTFail("Legacy file browser may not request a volume")
        } catch { XCTAssertEqual(error as? TransferError, .permission) }
    }
}
