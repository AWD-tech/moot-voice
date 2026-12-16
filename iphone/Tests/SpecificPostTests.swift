import XCTest

@testable import MootLab

final class SpecificPostTests: XCTestCase {
  func testCanonicalLinkRoundTripsWithoutChangingAuthorOrID() throws {
    let link = "https://x.com/User_42/status/1875303115566608391"
    let post = try XCTUnwrap(SpecificPost.parse(link))
    XCTAssertEqual(post, SpecificPost(author: "User_42", id: "1875303115566608391"))
    XCTAssertEqual(post.url?.absoluteString, link)
    let decoded = try JSONDecoder().decode(SpecificPost.self, from: JSONEncoder().encode(post))
    XCTAssertEqual(decoded.url?.absoluteString, link)
  }

  func testRejectsNoncanonicalLinksAndMultipleTargets() {
    let link = "https://x.com/name/status/42"
    for raw in [
      "http://x.com/name/status/42", "https://www.x.com/name/status/42",
      "https://x.com@evil.test/name/status/42", "https://x.com:443/name/status/42",
      "https://x.com/name/../name/status/42", "https://x.com/%6Eame/status/42",
      "https://x.com/i/status/42", "https://x.com/name/statuses/42",
      "https://x.com/name/status/%34%32", "https://x.com/name/status/42/photo/1",
      link + "/", link + "?s=20", link + "#likes", link + "\n", link + "\u{202E}",
      " " + link, "like " + link, link + " " + link, link + " then follow",
    ] {
      XCTAssertNil(SpecificPost.parse(raw), raw)
    }
  }

  func testRejectsInvalidDecodedFieldsBeforeOpening() throws {
    for author in ["", "i", "abc-def", "some.one", "@User", "1234567890123456", "a/b", "å", "K"] {
      let bad = SpecificPost(author: author, id: "42")
      let decoded = try JSONDecoder().decode(SpecificPost.self, from: JSONEncoder().encode(bad))
      XCTAssertFalse(decoded.valid)
      XCTAssertNil(decoded.url)
    }
    for id in ["", "0", "042", "-1", "+42", "４２", "42?x", "42/1", "18446744073709551616"] {
      let bad = SpecificPost(author: "name", id: id)
      XCTAssertFalse(bad.valid)
      XCTAssertNil(bad.url)
    }
  }
}
