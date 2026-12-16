import XCTest

@testable import MootCore
@testable import MootLab

final class WatchLearnTests: XCTestCase {
  typealias Step = LearnedBehavior<DeviceApp, DeviceCommand.Page>
  typealias Learning = WatchLearn<Step>

  func testOptInAndSeparateReview() {
    var learn = Learning()
    learn.record(.tasks)
    learn.verified(.show(.notes), for: nil)
    XCTAssertTrue(learn.draft.isEmpty && learn.idle)
    learn.start()
    let session = learn.session
    learn.start()
    XCTAssertEqual(session, learn.session)
    learn.record(.reply)
    learn.verified(.show(.messages), for: session)
    XCTAssertFalse(learn.save())
    XCTAssertTrue(learn.saved.isEmpty)
    learn.stop()
    learn.record(.newTask)
    learn.verified(.clock(.timers), for: session)
    XCTAssertEqual(learn.draft, [.reply, .show(.messages)])
    XCTAssertTrue(learn.reviewing && learn.saved.isEmpty)
    XCTAssertTrue(learn.save())
    XCTAssertEqual(learn.saved.first?.steps, [.reply, .show(.messages)])
    XCTAssertTrue(learn.idle && learn.draft.isEmpty)
  }

  func testReviewImportEditDeleteAndLateReceipts() throws {
    var learn = Learning()
    learn.start()
    let oldSession = learn.session
    learn.discard()
    learn.start()
    learn.verified(.show(.messages), for: oldSession)
    learn.preview([.show(.calendar)])
    XCTAssertTrue(learn.draft.isEmpty)
    learn.discard()
    learn.preview([.show(.notes), .clock(.timers), .show(.messages)])
    XCTAssertTrue(learn.reviewing && learn.saved.isEmpty)
    learn.start()
    XCTAssertNil(learn.session)
    learn.remove(0)
    learn.moveUp(1)
    learn.moveUp(0)
    learn.remove(-1)
    XCTAssertTrue(learn.save())
    let original = try XCTUnwrap(learn.saved.first)
    XCTAssertEqual(original.steps, [.show(.messages), .clock(.timers)])
    learn.edit(original.id)
    learn.remove(0)
    learn.discard()
    XCTAssertEqual(learn.saved, [original])
    learn.edit(original.id)
    learn.remove(1)
    XCTAssertTrue(learn.save())
    XCTAssertEqual(learn.saved.map(\.steps), [[.show(.messages)]])
    learn.delete(original.id)
    XCTAssertTrue(learn.saved.isEmpty)
  }

  func testCapAndExplicitPersistence() throws {
    var learn = Learning()
    learn.start()
    for _ in 0...Learning.maxSteps { learn.record(.appendNote) }
    XCTAssertNil(learn.session)
    XCTAssertEqual(learn.draft.count, Learning.maxSteps)
    XCTAssertTrue(learn.reviewing && learn.save())
    learn.start()
    learn.record(.show(.messages))
    let data = try JSONEncoder().encode(learn.saved)
    XCTAssertFalse(String(decoding: data, as: UTF8.self).contains("Messages"))
    let saved = try JSONDecoder().decode([Learning.Routine].self, from: data)
    let loaded = Learning(saved: saved + saved)
    XCTAssertTrue(loaded.idle && loaded.draft.isEmpty)
    XCTAssertEqual(loaded.saved, learn.saved)
    let bad = Data(#"{"show":{"_0":"https://example.org"}}"#.utf8)
    XCTAssertThrowsError(try JSONDecoder().decode(Step.self, from: bad))
  }

  func testNoEmptyRoutineOrSilentEviction() {
    var learn = Learning()
    learn.start()
    learn.stop()
    XCTAssertFalse(learn.save())
    learn.discard()
    for _ in 0..<Learning.maxRoutines {
      learn.preview([.tasks])
      XCTAssertTrue(learn.save())
    }
    let original = learn.saved
    learn.start()
    learn.preview([.reply])
    XCTAssertTrue(learn.idle)
    XCTAssertFalse(learn.save())
    XCTAssertEqual(learn.saved, original)
  }
}
