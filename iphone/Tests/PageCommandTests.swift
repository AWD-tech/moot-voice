import XCTest

@testable import MootCore

final class PageCommandTests: XCTestCase {
  func testSpeech() {
    XCTAssertEqual(PageCommand.parse("Tap English."), .tap("english"))
    XCTAssertEqual(PageCommand.parse("Click About us"), .tap("about us"))
    XCTAssertEqual(PageCommand.parse("Show links"), .list)
    XCTAssertEqual(PageCommand.parse("Scroll up"), .scroll(-1))
    XCTAssertEqual(PageCommand.parse("Go back"), .back)
    XCTAssertEqual(PageCommand.parse("Stop"), .stop)
    XCTAssertNil(PageCommand.parse("tap"))
    XCTAssertNil(PageCommand.parse("tap A\nTap B"))
    XCTAssertNil(PageCommand.parse("Send an email"))
  }
  func testWebsiteRouting() {
    XCTAssertEqual(PhoneCommand.parse("Browse example dot org"), .browse("example.org"))
    XCTAssertEqual(PhoneCommand.parse("Open Wikipedia"), .browse("www.wikipedia.org"))
    XCTAssertEqual(PhoneCommand.parse("Open example.org"), .website("example.org"))
    XCTAssertNil(PhoneCommand.parse("Browse https://example.org/private"))
    XCTAssertNil(PhoneCommand.parse("Browse http://localhost"))
  }
  func testNavigationConfinement() throws {
    let root = try XCTUnwrap(PhoneCommand.browse("www.wikipedia.org").url)
    for spelling in ["https://en.wikipedia.org/wiki/Bird", "https://www.wikipedia.org"] {
      XCTAssertTrue(PageCommand.allows(try XCTUnwrap(URL(string: spelling)), from: root))
    }
    for spelling in [
      "https://example.org", "https://wikipedia.org.example.org", "https://en.wikipedia.org:9000/",
      "https://user@en.wikipedia.org", "http://en.wikipedia.org", "file:///test",
      "shortcuts://run-shortcut?name=a", "https://notwikipedia.org",
    ] {
      XCTAssertFalse(PageCommand.allows(try XCTUnwrap(URL(string: spelling)), from: root))
    }
    let normal = try XCTUnwrap(PhoneCommand.browse("example.org").url)
    XCTAssertTrue(
      PageCommand.allows(try XCTUnwrap(URL(string: "https://www.example.org/")), from: normal))
    XCTAssertFalse(PageCommand.allows(root, from: normal))
  }
  func testNativeGuidanceDoesNotClaimExecution() {
    XCTAssertTrue(
      NativeGuide.instructions("Show stopwatch")?.contains("Apple Voice Control") == true)
    XCTAssertTrue(
      NativeGuide.instructions("Open Calculator")?.contains("Apple Voice Control") == true)
    XCTAssertTrue(NativeGuide.instructions("Tap Submit")?.contains("Show names") == true)
    XCTAssertNil(NativeGuide.instructions("Type my address"))
  }
}
