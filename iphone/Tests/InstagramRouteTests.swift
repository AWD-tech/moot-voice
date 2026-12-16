import XCTest
@testable import MootCore
final class InstagramRouteTests: XCTestCase {
  func testExactProfileLinkOnly() {
    XCTAssertEqual(PhoneCommand.parse("Find @NASA on Instagram")?.url?.absoluteString, "https://www.instagram.com/nasa/")
    XCTAssertTrue(PhoneCommand.parse("Search Instagram for nasa")?.requiresInstalledApp == true)
    for handle in ["../nasa","accounts","direct","nasa?next=app","nasa and follow","@","nasa/test","nasa#post"] {
      XCTAssertNil(PhoneCommand.lookup(.instagram,handle).url)
      XCTAssertNil(PhoneCommand.parse("Search Instagram for "+handle))
    }
  }
}
