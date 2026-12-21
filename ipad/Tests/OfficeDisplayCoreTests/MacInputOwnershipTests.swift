import XCTest
@testable import OfficeDisplayCore

final class MacInputOwnershipTests: XCTestCase {
    func testOnlyPrimaryDragAndHeldControlWithHorizontalArrowHintAnimation() {
        var owners = MacInputOwnership()
        func animation(_ input: PCInput, _ from: MacInputOwnership.Owner = .primary) -> Bool {
            guard let accepted = owners.accept(input, from: from) else { return false }
            return owners.expectsAnimation(accepted, from: from)
        }
        for (ctrl, arrow) in [(17, 37), (0x11d, 0x1cd), (0x19d, 0x1cb)] {
            XCTAssertFalse(animation(.key(ctrl, true)))
            XCTAssertTrue(animation(.key(arrow, true)))
            XCTAssertFalse(animation(.key(arrow, false)))
            XCTAssertFalse(animation(.key(40, true)))
            _ = owners.release()
            XCTAssertFalse(animation(.key(arrow, true)))
            _ = owners.release()
            XCTAssertFalse(animation(.key(ctrl, true), .companion))
            XCTAssertFalse(animation(.key(arrow, true)))
            _ = owners.release()
        }
        XCTAssertFalse(animation(.move(15, 4)))
        XCTAssertFalse(animation(.click(15, 4, 1, true)))
        XCTAssertTrue(animation(.move(19, 5)))
        XCTAssertTrue(animation(.relative(0, -1)))
        XCTAssertFalse(animation(.relative(0, 0)))
        XCTAssertFalse(animation(.button(1, false)))
        XCTAssertFalse(animation(.relative(1, 1)))
        XCTAssertFalse(animation(.button(1, true), .companion))
        XCTAssertFalse(animation(.relative(1, 1), .companion))
    }

    func testClicksCannotSpanOwnersOrSessionBoundaries() {
        var input = MacInputOwnership()
        func pair(_ owner: MacInputOwnership.Owner) -> UInt64 {
            XCTAssertNotNil(input.accept(.click(12, 9, 1, true), from: owner))
            XCTAssertNotNil(input.accept(.click(12, 9, 1, false), from: owner))
            return input.pointerEpoch
        }
        let first = pair(.primary)
        XCTAssertEqual(pair(.primary), first)
        let second = pair(.companion)
        XCTAssertNotEqual(first, second)
        XCTAssertEqual(pair(.companion), second)
        XCTAssertTrue(input.release(.companion).isEmpty)
        let third = pair(.companion)
        XCTAssertNotEqual(second, third)
        XCTAssertTrue(input.release().isEmpty)
        XCTAssertNotEqual(third, pair(.companion))
    }

    func testResizeReleasesSharedKeysAndMultipleButtonsExactlyOnce() {
        var input = MacInputOwnership()
        _ = input.accept(.key(17, true), from: .primary)
        _ = input.accept(.button(3, true), from: .companion)
        _ = input.accept(.key(0x11d, true), from: .companion)
        _ = input.accept(.key(65, true), from: .primary)
        _ = input.accept(.click(18, 8, 1, true), from: .companion)
        XCTAssertEqual(input.release(), [.button(1, false), .key(65, false), .button(3, false), .key(17, false)])
        XCTAssertTrue(input.release().isEmpty)
        XCTAssertNil(input.accept(.click(18, 8, 1, false), from: .companion))
        XCTAssertNotNil(input.accept(.move(1, 1), from: .primary))
    }

    func testWireAliasesAndReverseReleasePreserveTheOtherOwnersModifier() {
        var input = MacInputOwnership()
        XCTAssertEqual(input.accept(.key(17, true), from: .primary), .key(17, true))
        XCTAssertNil(input.accept(.key(0x11d, true), from: .primary))
        XCTAssertNil(input.accept(.key(0x11d, true), from: .companion))
        XCTAssertEqual(input.accept(.key(0x19d, true), from: .companion), .key(0x19d, true))
        XCTAssertEqual(input.accept(.button(3, true), from: .companion), .button(3, true))
        XCTAssertEqual(input.accept(.key(65, true), from: .companion), .key(65, true))
        XCTAssertNil(input.accept(.key(65, false), from: .primary))
        XCTAssertEqual(input.release(.companion), [.key(65, false), .button(3, false), .key(0x19d, false)])
        XCTAssertEqual(input.release(.companion), [])
        XCTAssertEqual(input.release(.primary), [.key(17, false)])
    }

    func testFirstOwnerMayReleaseFirstAndUnknownKeyCannotAccumulate() {
        var input = MacInputOwnership()
        XCTAssertEqual(input.accept(.key(65, true), from: .primary), .key(65, true))
        XCTAssertNil(input.accept(.key(0x11e, true), from: .companion))
        XCTAssertNil(input.accept(.key(65, false), from: .primary))
        XCTAssertNil(input.accept(.key(65535, true), from: .companion))
        XCTAssertEqual(input.accept(.key(65, false), from: .companion), .key(65, false))
        XCTAssertTrue(input.release(.companion).isEmpty)
    }

    func testDragExcludesEveryForeignPointerCommandUntilLastButtonUp() {
        var input = MacInputOwnership()
        let start = PCInput.click(12, 20, 1, true)
        XCTAssertEqual(input.accept(start, from: .primary), start)
        XCTAssertNotNil(input.accept(.button(3, true), from: .primary))
        for other in [PCInput.move(80, 22), .relative(-4, 9), .button(1, false), .click(1, 2, 3, true),
                      .scroll(120, 0), .scrollAt(x: 1, y: 2, vertical: 120, horizontal: 0)] {
            XCTAssertNil(input.accept(other, from: .companion))
        }
        XCTAssertEqual(input.accept(.text("合成"), from: .companion), .text("合成"))
        XCTAssertNotNil(input.accept(.move(40, 8), from: .primary))
        XCTAssertNotNil(input.accept(.click(40, 8, 1, false), from: .primary))
        XCTAssertNil(input.accept(.relative(1, 1), from: .companion))
        XCTAssertEqual(input.release(.primary), [.button(3, false)])
        XCTAssertNil(input.accept(.click(4, 5, 3, false), from: .companion))
        XCTAssertNotNil(input.accept(.relative(1, 1), from: .companion))
        XCTAssertTrue(input.release(.companion).isEmpty)
    }
}
