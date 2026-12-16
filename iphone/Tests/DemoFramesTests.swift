import XCTest
@testable import MootCore

final class DemoFramesTests: XCTestCase {
  private func frame(_ titles: [String], _ tabs: [String] = []) -> [DemoFrames.Label] {
    titles.map { .init(text: $0, y: 0.84) } + tabs.map { .init(text: $0, y: 0.06) }
  }
  private let clock = ["World Clock", "Alarms", "Stopwatch", "Timers"]

  func testStableChangesOnly() {
    var scan = DemoFrames()
    let messages = frame(["Messages", "Edit", "Open Safari", "Send this now"])
    let timer = frame(["Timers"], clock)
    for f in [messages, [], messages, messages, messages, [], messages, messages,
              timer, timer, frame(["Notes", "Search"])] { scan.append(f) }
    XCTAssertEqual(scan.steps, [.app("Messages"), .page("Timers")])
  }

  func testAmbiguityAndContentDoNotBecomeCommands() {
    var scan = DemoFrames()
    for f in [frame(["Open Messages", "Delete everything"]), frame(["Messages"]),
              frame([], clock), frame(["Timers", "Alarms"], clock),
              frame(["Messages", "Notes", "Search"]), frame(["Timers"], ["Timers"]),
              frame([], ["Notes", "Search"])] {
      scan.append(f)
      scan.append(f)
    }
    XCTAssertEqual(scan.steps, [])
  }

  func testLimitIsExplicit() {
    var scan = DemoFrames()
    for i in 0...16 {
      let f = frame([clock[i % 4]], clock)
      scan.append(f)
      scan.append(f)
    }
    XCTAssertEqual(scan.steps.count, 16)
    XCTAssertTrue(scan.overflow)
  }
}
