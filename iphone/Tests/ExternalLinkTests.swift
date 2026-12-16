import XCTest

@testable import MootCore

final class ExternalLinkTests: XCTestCase {
  func testWebsitesRequireAnExternalHandoff() {
    for phrase in ["Browse example dot org", "Open example.org", "Go to example.org"] {
      let action = PhoneCommand.parse(phrase)
      XCTAssertEqual(action, .website("example.org"))
      XCTAssertEqual(action?.url?.absoluteString, "https://example.org/")
      XCTAssertTrue(action?.title.contains("outside Moot") == true)
    }
    XCTAssertEqual(PhoneCommand.parse("Open Wikipedia"), .website("www.wikipedia.org"))
  }
  func testNoEmbeddedNavigationOrNonWebLinks() {
    for phrase in [
      "Open in Moot example.org", "Browse https://example.org/private",
      "Browse http://localhost", "Browse file:///private", "Browse example.org@localhost",
      "Browse javascript:alert(1)", "Tap English", "Show links", "Go back",
    ] {
      XCTAssertNil(PhoneCommand.parse(phrase))
    }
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
