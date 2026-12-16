import XCTest
@testable import MootCore

final class DirectMessageTests: XCTestCase {
  let alex = DirectMessage.Contact(given: "Alex", middle: "", family: "Lee", phones: ["+1 (202) 555-0100"])
  let request = DirectMessage.Request.draft(name: "Alex", body: "I’ll be there!")

  func testDirectRequestsOnly() {
    for command in ["Message Alex saying I’ll be there!", "Text Alex saying I’ll be there!",
                    "Could you please text Alex saying I’ll be there!"] {
      XCTAssertEqual(DirectMessage.parse(command), request)
    }
    for command in ["Draft message Hello", "Open Messages", "Reply saying Hello", "Ask about Alex"] {
      XCTAssertNil(DirectMessage.parse(command))
    }
    for command in ["Text Alex", "Message Alex saying ", "Message +123456789 saying Hi",
                    "Text Alex saying Hi\nthere", "Text Alex saying password", "Text Alex saying 123456"] {
      XCTAssertEqual(DirectMessage.parse(command), .invalid)
    }
  }

  func testExplicitSendPhraseKeepsOnlyTheIntendedBody() throws {
    for text in [
      "Open iMessage, respond to Alex with Thanks for checking in and send",
      "Open Messages and respond to Alex with Thanks for checking in, and send.",
      "Open iMessage reply to Alex with Thanks for checking in and send!",
    ] {
      let parsed = try XCTUnwrap(DirectMessage.parse(text))
      XCTAssertEqual(parsed, .draft(name: "Alex", body: "Thanks for checking in", sendRequested: true))
      let reviewed = try XCTUnwrap(DirectMessage.resolve(parsed, contacts: [alex], limited: true))
      XCTAssertEqual(reviewed.body, "Thanks for checking in")
      XCTAssertTrue(reviewed.sendRequested)
    }
    XCTAssertEqual(DirectMessage.parse("Open Messages, respond to Alex with A+B, thanks!"),
                   .draft(name: "Alex", body: "A+B, thanks!"))
  }

  func testExactUniqueContactAndPhone() throws {
    let second = DirectMessage.Contact(given: "Alex", middle: "", family: "Ray", phones: ["2025550111"])
    for contacts in [[], [alex, second], [alex, alex]] as [[DirectMessage.Contact]] {
      XCTAssertNil(DirectMessage.resolve(request, contacts: contacts, limited: false))
    }
    for numbers in [[], ["123"], ["2025550111", "2025550122"], ["2025550111;1"], ["2025550111,2025550122"]] {
      let bad = DirectMessage.Contact(given: "Alex", middle: "", family: "Lee", phones: numbers)
      XCTAssertNil(DirectMessage.resolve(request, contacts: [bad], limited: true))
    }
    let specific = DirectMessage.Request.draft(name: "alex lee", body: "Hello")
    let match = try XCTUnwrap(DirectMessage.resolve(specific, contacts: [alex, second], limited: true))
    XCTAssertEqual(match.number, "+12025550100")
    for part in ["Alex Lee", "+12025550100", "Hello", "only among contacts", "press Send"] {
      XCTAssertTrue(match.detail.contains(part))
    }
    XCTAssertNil(DirectMessage.resolve(.draft(name: "Al", body: "Hi"), contacts: [alex], limited: false))
  }

  func testPrivateReviewExpiresAndCanBeConsumedOnlyOnce() throws {
    let message = try XCTUnwrap(DirectMessage.resolve(request, contacts: [alex], limited: false))
    let now = Date(), revision = UUID()
    let token = Approval(action: .addressed(message), revision: revision, issued: now)
    var offer: Approval? = token
    XCTAssertNil(Approval.consume(&offer, id: UUID(), revision: revision, now: now))
    XCTAssertEqual(Approval.consume(&offer, id: token.id, revision: revision, now: now), token.action)
    XCTAssertNil(Approval.consume(&offer, id: token.id, revision: revision, now: now))
    offer = token
    XCTAssertNil(Approval.consume(&offer, id: token.id, revision: revision, now: now.addingTimeInterval(45)))
  }
}
