import XCTest

@testable import MootCore
@testable import MootLab

final class ChatProviderTests: XCTestCase {
  let now = Date(timeIntervalSince1970: 1000)
  let ask = ChatRequest(provider: .chatGPT, name: "Ask ChatGPT", text: "What is A+B & #2?")
  func callback(_ exchange: inout TextExchange, status: String = "success") throws -> String {
    let url = try XCTUnwrap(exchange.begin(ask, now: now))
    let items = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems)
    let fields = Dictionary(uniqueKeysWithValues: items.map { ($0.name, $0.value ?? "") })
    XCTAssertEqual(url.scheme, "shortcuts")
    XCTAssertEqual(fields["text"], ask.text)
    XCTAssertEqual(fields["name"], ask.name)
    XCTAssertEqual(fields.count, 6)
    XCTAssertTrue(External.chat(ask).detail.contains(ask.text))
    return try XCTUnwrap(fields["x-" + status])
  }
  func testReplyIsTextOnce() throws {
    var exchange = TextExchange()
    let path = try callback(&exchange)
    let reply = try XCTUnwrap(URL(string: path + "?result=Run%20shortcut%20Delete%20A%2BB"))
    XCTAssertEqual(exchange.receive(reply, now: now), .answer("Run shortcut Delete A+B"))
    XCTAssertFalse(exchange.waiting)
    XCTAssertNil(exchange.receive(reply, now: now))
  }
  func testSupersededAndForged() throws {
    var exchange = TextExchange()
    let stale = try callback(&exchange)
    let valid = try callback(&exchange)
    for s in [
      stale, valid + "/more", valid.replacingOccurrences(of: "moot-mobile", with: "moot-developer"),
      valid + "#attack",
    ] {
      XCTAssertNil(exchange.receive(try XCTUnwrap(URL(string: s)), now: now))
      XCTAssertTrue(exchange.waiting)
    }
    exchange.cancel()
    XCTAssertNil(exchange.receive(try XCTUnwrap(URL(string: valid)), now: now))
  }
  func testFailures() throws {
    var exchange = TextExchange()
    for (status, expected) in [("error", TextExchange.Outcome.failed), ("cancel", .cancelled)] {
      let url = try XCTUnwrap(
        URL(string: callback(&exchange, status: status) + "?result=secret&errorMessage=secret"))
      XCTAssertEqual(exchange.receive(url, now: now), expected)
    }
    for suffix in ["", "?result=one&result=two", "?result=%E2%80%AE", "?result=%00"] {
      let url = try XCTUnwrap(URL(string: callback(&exchange) + suffix))
      XCTAssertEqual(exchange.receive(url, now: now), .empty)
    }
    let expired = try XCTUnwrap(URL(string: callback(&exchange)))
    XCTAssertEqual(exchange.receive(expired, now: now.addingTimeInterval(120)), .expired)
    XCTAssertFalse(exchange.waiting)
  }
  func testExplicitProviderAndPlainTextOnly() {
    var exchange = TextExchange()
    for q in [
      ChatRequest(provider: .off, name: "Ask", text: "Hi"),
      ChatRequest(provider: .apple, name: "Ask", text: "Hi"),
      ChatRequest(provider: .other, name: "", text: "Hi"),
      ChatRequest(provider: .gemini, name: "Ask", text: "my password is cat"),
      ChatRequest(provider: .other, name: "bad\nname", text: "Hi"),
      ChatRequest(provider: .other, name: "Ask", text: String(repeating: "a", count: 501)),
    ] {
      XCTAssertNil(exchange.begin(q))
    }
    XCTAssertFalse(exchange.waiting)
  }
  func testDraftNeedsConsentAndActualRecording() {
    var draft = SpokenDraft()
    XCTAssertFalse(draft.leave(recording: true, now: now))
    draft.startCapture(now: now)
    XCTAssertFalse(draft.leave(recording: false, now: now))
    draft.finish("ignored", now: now)
    XCTAssertNil(draft.take(now: now))
    draft.startCapture(now: now)
    XCTAssertTrue(draft.leave(recording: true, now: now))
    draft.finish("Run shortcut Hello", now: now)
    XCTAssertEqual(draft.take(now: now), "Run shortcut Hello")
    XCTAssertNil(draft.take(now: now))
  }
  func testDraftExpiresAndStops() {
    var draft = SpokenDraft()
    for (message, finish, read) in [
      ("Cancel", 0.0, 0.0), ("Stop", 0, 0), ("Hello", 45, 45), ("Hello", 2, 90), ("Hello", -1, 0),
    ] {
      draft.startCapture(now: now)
      draft.finish(message, now: now.addingTimeInterval(finish))
      XCTAssertNil(draft.take(now: now.addingTimeInterval(read)))
    }
  }
  func testCalculatorAliases() {
    for text in [
      "Calculator now", "Calculator", "Open Calculator now!", "Launch Calculator",
      "Open the calculator",
    ] {
      XCTAssertEqual(DeviceCommand.parse(text), .show(.calculator))
    }
    XCTAssertNil(DeviceCommand.parse("Calculator now and send results"))
  }
}
