import XCTest
@testable import MootCore

final class MessageHandoffTests: XCTestCase {
  func testDeliveryNeedsAnExplicitSeparateDecision() {
    for invalid in ["yes", "Run once", "Confirm", "send now?", "send now and delete", "don't send now", "send"] {
      XCTAssertNil(MessageHandoff.decision(invalid))
    }
    XCTAssertEqual(MessageHandoff.decision("Send now."), true)
    XCTAssertEqual(MessageHandoff.decision("Cancel"), false)
  }
  func testUserPhraseWithOneNumberAndExactContents() throws {
    let person = DirectMessage.Contact(given: "Alex", middle: "", family: "Example", phones: ["+1 (202) 555-0147"])
    let request = try XCTUnwrap(DirectMessage.parse("Open iMessage respond to Alex with Thanks & see you at 6 + 1 and send"))
    let match = try XCTUnwrap(DirectMessage.resolve(request, contacts: [person], limited: true))
    let url = try XCTUnwrap(MessageHandoff.url(match))
    let items = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems)
    XCTAssertEqual(url.scheme, "shortcuts")
    XCTAssertEqual(url.host, "run-shortcut")
    XCTAssertEqual(items.count, 3)
    let input = try XCTUnwrap(items.first { $0.name == "text" }?.value)
    XCTAssertEqual(try JSONDecoder().decode([String:String].self, from: Data(input.utf8)),
      ["recipient":"+12025550147","message":"Thanks & see you at 6 + 1"])
    XCTAssertNil(DirectMessage.resolve(request, contacts: [person,person], limited: true))
    let draft = try XCTUnwrap(DirectMessage.resolve(.draft(name: "Alex", body: "Hi"), contacts: [person], limited: true))
    XCTAssertNil(MessageHandoff.url(draft))
  }
}
