import XCTest

@testable import MootCore

final class PhoneCommandTests: XCTestCase {
  func testMapsAndSearchKeepUserInputInOneParameter() throws {
    for (prompt, host, key) in [
      ("Walk to ", "maps.apple.com", "destination"),
      ("Search the App Store for ", "apps.apple.com", "term"),
      ("Search Apple Music for ", "music.apple.com", "term"),
      ("Find in Maps ", "maps.apple.com", "query"),
      ("Search the web for ", "duckduckgo.com", "q"),
    ] {
      let text = "C++ & tea?mode=bad#exit"
      let url = try XCTUnwrap(PhoneCommand.parse(prompt + text)?.url)
      XCTAssertEqual(url.host, host)
      let items = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems)
      XCTAssertEqual(items.first(where: { $0.name == key })?.value, text)
      XCTAssertEqual(
        items.filter({ $0.name == "mode" }).first?.value, key == "destination" ? "walking" : nil)
    }
  }
  func testWebsiteRejectsAmbiguousDestination() {
    for site in [
      "file:///etc", "10.0.0.1", "example.com:80", "x.io@other.org", "x.local", "x.com/path",
      "x.io?token=private", "a.com\nmore", "ab\u{202e}.org",
    ] {
      XCTAssertNil(PhoneCommand.parse("Open " + site))
    }
    XCTAssertEqual(
      PhoneCommand.parse("Can you please open example.org")?.url?.absoluteString,
      "https://example.org/")
  }
  func testDraftDoesNotSubmit() {
    XCTAssertEqual(PhoneCommand.parse("Draft an email New order"), .draft(.email, "New order"))
    XCTAssertEqual(PhoneCommand.parse("Draft message See you!"), .draft(.message, "See you!"))
    XCTAssertEqual(PhoneCommand.parse("Draft event Picnic"), .draft(.event, "Picnic"))
    XCTAssertNil(PhoneCommand.parse("Send a message now"))
    XCTAssertNil(PhoneCommand.parse("Draft message Call me")?.url)
  }
  func testShortcutBindings() throws {
    let binding = try XCTUnwrap(ShortcutBinding(phrase: "Start work", name: "My Flow"))
    for phrase in ["cancel", "stop", "Run once", "yes", "never mind", "", "a\nb"] {
      XCTAssertNil(ShortcutBinding(phrase: phrase, name: "Other"))
    }
    XCTAssertEqual(
      ShortcutBinding.resolve("Start work.", in: [binding]), .shortcut(name: "My Flow", input: nil))
    XCTAssertNil(ShortcutBinding.resolve("Start work and send", in: [binding]))
    XCTAssertNil(ShortcutBinding.resolve("Start work", in: [binding, binding]))
    XCTAssertEqual(
      try JSONDecoder().decode(ShortcutBinding.self, from: JSONEncoder().encode(binding)), binding)
  }
}
