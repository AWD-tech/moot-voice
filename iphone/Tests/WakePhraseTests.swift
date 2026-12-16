import XCTest
@testable import MootCore

final class WakePhraseTests: XCTestCase {
  func testAmbientInputCannotActOrApprove() {
    for text in ["he said hey moot open Maps", "open Messages", "Hey Moot", "hey moon, send", "Hey Moot, confirm.", "Hey Moot send now", "Hey Moot, run once"] {
      XCTAssertNil(WakePhrase.command(text))
    }
    XCTAssertEqual(WakePhrase.command("Hey Moot, Open Instagram"), "Open Instagram")
    XCTAssertEqual(WakePhrase.command("Hey, Moot. Show stopwatch"), "Show stopwatch")
    XCTAssertEqual(WakePhrase.command("Stop listening."), "stop")
  }
}
