import XCTest
@testable import MootCore

final class PhoneActionTests: XCTestCase {
  private let now = Date(timeIntervalSince1970: 1000)

  func testNewReminder() throws {
    for command in ["Remind me to buy milk", "Add reminder: buy milk", "Create a reminder to buy milk",
                    "Set a reminder to buy milk", "New reminder buy milk"] {
      let action = try XCTUnwrap(PhoneAction.parse(command))
      XCTAssertEqual(action, .reminder("buy milk"))
      XCTAssertTrue(action.detail.contains("buy milk"))
      XCTAssertTrue(action.detail.contains("without a date"))
    }
  }

  func testRefusesUnsupportedSchedulesAndEdits() {
    for command in ["Remind me to call tomorrow", "Remind me to call at 9",
                    "Add reminder: Coffee Friday", "Set a reminder to run in 20 minutes",
                    "New reminder call 9:30", "Add reminder: leave 2/12", "Remind me to run daily",
                    "Remind me to call when I get home", "Delete a reminder", "Remind me to ",
                    "Add a reminder to", "New reminder run Thursdays",
                    "New reminder: A\nB", "New reminder: \u{202e}go"] {
      XCTAssertNil(PhoneAction.parse(command), command)
    }
  }

  func testOnlyExplicitNamedShortcut() throws {
    for text in ["Run shortcut", "Run shortcut: ", "Run shortcut with input Hi",
                 "Run shortcut Photo with input:", "Run shortcut A\nB", "Open my shortcuts",
                 "shortcuts://run-shortcut?name=Test"] {
      XCTAssertNil(PhoneAction.parse(text), text)
    }
    let action = try XCTUnwrap(PhoneAction.parse("Run shortcut Morning Light"))
    XCTAssertEqual(action, .shortcut(name: "Morning Light", input: nil))
    let ticket = ShortcutTicket(scheme: "moot-mobile")
    let items = try query(ticket, action)
    XCTAssertNil(items["input"])
    XCTAssertNil(items["text"])
    XCTAssertTrue(action.detail.contains("No input"))
  }

  private func query(_ ticket: ShortcutTicket, _ action: PhoneAction) throws -> [String: String] {
    let url = try XCTUnwrap(ticket.launchURL(for: action))
    let parts = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false))
    XCTAssertEqual(parts.scheme, "shortcuts")
    XCTAssertEqual(parts.host, "x-callback-url")
    XCTAssertEqual(parts.path, "/run-shortcut")
    let items = try XCTUnwrap(parts.queryItems)
    XCTAssertEqual(items.count, Set(items.map(\.name)).count)
    return Dictionary(uniqueKeysWithValues: items.map { ($0.name, $0.value ?? "") })
  }

  func testInputAndNameUseSeparateEncodedFields() throws {
    let name = "Notes + ideas & 東京"
    let value = "A+B &x-success=bad://action?name=oops#😀"
    let action = try XCTUnwrap(PhoneAction.parse("Run shortcut \(name) with input: \(value)"))
    XCTAssertEqual(action, .shortcut(name: name, input: value))
    XCTAssertTrue(action.detail.contains(name))
    XCTAssertTrue(action.detail.contains(value))
    let ticket = ShortcutTicket(scheme: "moot-developer")
    let items = try query(ticket, action)
    XCTAssertEqual(items["name"], name)
    XCTAssertEqual(items["input"], "text")
    XCTAssertEqual(items["text"], value)
    XCTAssertEqual(items.count, 6)
    XCTAssertTrue(items["x-success"]?.hasPrefix("moot-developer://shortcut-result/") == true)
  }

  func testReportsOnlyOnceAndIgnoresResultText() throws {
    for result in ["success", "error", "cancel"] {
      let ticket = ShortcutTicket(scheme: "moot-mobile", now: now)
      var pending: ShortcutTicket? = ticket
      let items = try query(ticket, .shortcut(name: "Read", input: nil))
      let callback = try XCTUnwrap(items["x-" + result])
      let url = try XCTUnwrap(URL(string: callback + "?result=SECRET&errorMessage=SECRET"))
      let status = try XCTUnwrap(ShortcutTicket.consume(&pending, url: url, now: now))
      XCTAssertTrue(status.contains("reported"))
      XCTAssertFalse(status.contains("SECRET"))
      XCTAssertNil(ShortcutTicket.consume(&pending, url: url, now: now))
      XCTAssertNil(pending)
    }
  }

  func testCallbackBoundToBuildRunAndLifetime() throws {
    let ticket = ShortcutTicket(scheme: "moot-mobile", now: now)
    let path = "/\(ticket.nonce.uuidString)/success"
    var pending: ShortcutTicket? = ticket
    for input in ["moot-developer://shortcut-result" + path, "moot-mobile://other" + path,
                  "moot-mobile://shortcut-result/\(UUID().uuidString)/success",
                  "moot-mobile://shortcut-result" + path + "/run",
                  "moot-mobile://shortcut-result:80" + path] {
      XCTAssertNil(ShortcutTicket.consume(&pending, url: try XCTUnwrap(URL(string: input)), now: now))
      XCTAssertNotNil(pending)
    }
    for age in [-1.0, 120.0] {
      pending = ticket
      let url = try XCTUnwrap(URL(string: "moot-mobile://shortcut-result" + path))
      XCTAssertNil(ShortcutTicket.consume(&pending, url: url, now: now.addingTimeInterval(age)))
      XCTAssertNil(pending)
    }
  }
}
