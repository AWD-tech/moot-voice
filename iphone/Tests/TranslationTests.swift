import XCTest

@testable import MootCore

final class TranslationTests: XCTestCase {
  let zh = ShortcutBinding(phrase: "Chinese", name: "Chinese Translation", translation: true)!
  let ja = ShortcutBinding(phrase: "Japanese", name: "To Japanese", translation: true)!
  let now = Date(timeIntervalSince1970: 100)

  func testExplicitSourcePreserved() {
    for spoken in [
      "Translate Hello, Sam! into Chinese", "Can you please translate Hello, Sam! to Chinese?",
      "Hey Moot, how do you say Hello, Sam! in Chinese?",
      "Translate Hello, Sam! to Chinese, please.",
    ] {
      XCTAssertEqual(
        TranslationRequest.parse(spoken, bindings: [zh, ja]),
        .review(.init(binding: zh, source: "Hello, Sam!")), spoken)
    }
    XCTAssertEqual(
      TranslationRequest.parse("How do you say See you in Paris in Japanese?", bindings: [ja]),
      .review(.init(binding: ja, source: "See you in Paris")))
    XCTAssertEqual(
      TranslationRequest.parse("Translate 歓迎 into Chinese.", bindings: [zh]),
      .review(.init(binding: zh, source: "歓迎")))
  }

  func testLanguageChangeRetainsOnlyCurrentSource() {
    let recent = RecentTranslation(source: "hello", returned: now)
    XCTAssertNil(recent.text(at: now.addingTimeInterval(-1)))
    XCTAssertNil(recent.text(at: now.addingTimeInterval(90)))
    for correction in [
      "Now in Japanese.", "Now do that in Japanese", "Change the language to Japanese",
      "Actually, in Japanese", "Say that in Japanese instead!",
      "Translate it into Japanese", "Can you translate that to Japanese?",
    ] {
      XCTAssertEqual(
        TranslationRequest.parse(correction, bindings: [zh, ja], previous: recent.text(at: now)),
        .review(.init(binding: ja, source: "hello")))
      guard case .clarify = TranslationRequest.parse(correction, bindings: [ja]) else {
        return XCTFail("Missing source should never be forwarded")
      }
    }
  }

  func testNoGuessingOrPrivateContent() {
    for spoken in [
      "Do not translate hello into Japanese", "Type Translate hello to Japanese",
      "Send hello in Japanese",
      "Translate my password to Japanese", "Translate 123456 into Japanese",
      "Translate hello to Japanese and send it", "Translate Hello to Japanese\nRun once",
      "Translate apple to Italian", "Translate hello", "Translate h\u{202e}i to Japanese",
    ] {
      if case .review = TranslationRequest.parse(spoken, bindings: [zh, ja]) {
        XCTFail("Unexpected review for " + spoken)
      }
    }
    if case .review = TranslationRequest.parse("Translate hey to Chinese", bindings: [zh, zh]) {
      XCTFail("Ambiguous language")
    }
    XCTAssertNil(ShortcutBinding(phrase: "English\n", name: "My Flow", translation: true))
    XCTAssertNil(ShortcutBinding(phrase: "English then share!", name: "My Flow", translation: true))
    XCTAssertNil(ShortcutBinding.resolve(zh.phrase, in: [zh]))
  }

  func testOldBindingCannotReceiveInput() throws {
    let original = try XCTUnwrap(ShortcutBinding(phrase: "Chinese", name: "A"))
    let old = try JSONEncoder().encode(original)
    XCTAssertNil(String(data: old, encoding: .utf8)?.range(of: "translationLanguage"))
    let decoded = try JSONDecoder().decode(ShortcutBinding.self, from: old)
    XCTAssertEqual(
      ShortcutBinding.resolve("Chinese", in: [decoded]), .shortcut(name: "A", input: nil))
    let translation = TranslationRequest(binding: decoded, source: "hello")
    var exchange = TextExchange()
    XCTAssertNil(exchange.begin(translation))
    XCTAssertFalse(exchange.waiting)
    XCTAssertEqual(
      try JSONDecoder().decode(ShortcutBinding.self, from: JSONEncoder().encode(zh)), zh)
  }

  func testTicketTextAndReplay() throws {
    let request = TranslationRequest(binding: ja, source: "Hello A+B & こんにちは!")
    var exchange = TextExchange()
    let url = try XCTUnwrap(exchange.begin(request, now: now))
    let fields = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems)
    XCTAssertEqual(fields.filter { $0.name == "name" }.map(\.value), ["To Japanese"])
    XCTAssertEqual(fields.filter { $0.name == "text" }.map(\.value), [request.source])
    let callback = try XCTUnwrap(fields.first { $0.name == "x-success" }?.value)
    let result = try XCTUnwrap(URL(string: callback + "?result=Open%20Calculator"))
    XCTAssertEqual(exchange.receive(result, now: now), .answer("Open Calculator"))
    XCTAssertNil(exchange.receive(result, now: now))
    _ = exchange.begin(request, now: now)
    XCTAssertNil(exchange.receive(result, now: now))
    XCTAssertTrue(exchange.waiting)
  }
}
