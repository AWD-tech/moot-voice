import XCTest

@testable import MootCore

final class SocialSearchTests: XCTestCase {
  func testSearchReviewNamesTheAppAndPreservesTheQuery() throws {
    for (phrase, service) in [
      ("Search YouTube for Blue Jays", PhoneCommand.Service.youtube),
      ("Could you please search You Tube for Blue Jays", .youtube),
      ("Find Blue Jays on YouTube.", .youtube),
      ("Search Reddit for Blue Jays", .reddit),
      ("Search on Reddit for Blue Jays", .reddit),
      ("Search for Blue Jays on Reddit?", .reddit),
      ("Search Pinterest for Blue Jays", .pinterest),
      ("Find Blue Jays on Pinterest.", .pinterest),
      ("Search on GitHub for Blue Jays", .github),
      ("Search for Blue Jays on Git Hub?", .github),
    ] {
      let command = try XCTUnwrap(PhoneCommand.parse(phrase), phrase)
      XCTAssertEqual(command, .lookup(service, "Blue Jays"))
      XCTAssertTrue(command.requiresInstalledApp)
      XCTAssertTrue(command.title.contains(service.rawValue))
      XCTAssertTrue(command.detail.contains(service.rawValue))
      XCTAssertTrue(command.detail.contains("Blue Jays"))
    }
  }

  func testSearchEncodesOnlyOneQueryItem() throws {
    let term = "C++ & tea?next=https://example.org/a#b %2B café 東京"
    for (name, host, path, key) in [
      ("YouTube", "www.youtube.com", "/results", "search_query"),
      ("Reddit", "www.reddit.com", "/search/", "q"),
      ("Pinterest", "www.pinterest.com", "/search/pins/", "q"),
      ("GitHub", "github.com", "/search", "q"),
    ] {
      let url = try XCTUnwrap(PhoneCommand.parse("Search \(name) for \(term)")?.url)
      let parts = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false))
      XCTAssertEqual(parts.scheme, "https")
      XCTAssertEqual(parts.host, host)
      XCTAssertEqual(parts.path, path)
      XCTAssertNil(parts.fragment)
      XCTAssertEqual(parts.queryItems, [URLQueryItem(name: key, value: term)])
      XCTAssertFalse(url.absoluteString.contains("+"))
    }
  }

  func testOnlyExplicitSafeSearchesAreAccepted() {
    for phrase in [
      "Search YouTube for ", "Search Reddit for    ", "Find on YouTube", "Search Reddit",
      "Search YouTube for a\nb", "Search Reddit for a\u{202e}b",
      "Search YouTube for " + String(repeating: "a", count: 501),
      "Search Pinterest for   ", "Search GitHub for a\nb", "Find cats and share on Pinterest",
      "Search Git Hub for repos then follow the owner", "Search Pinterest for a\u{202e}b",
      "Post to Reddit", "Sign in to YouTube", "Search Reddit for cats and post a reply",
      "Search YouTube for music then subscribe", "Find an account and follow it on Reddit",
    ] {
      XCTAssertNil(PhoneCommand.parse(phrase), phrase)
    }
    XCTAssertNil(PhoneCommand.lookup(.pinterest, "cats and post a reply").url)
    XCTAssertNil(PhoneCommand.lookup(.github, "then sign in").url)
    XCTAssertNil(PhoneCommand.lookup(.reddit, "   ").url)
    XCTAssertNil(PhoneCommand.lookup(.youtube, "a\nb").url)
  }

  func testExistingRoutesKeepTheirHandoffAndReview() {
    for service in [PhoneCommand.Service.maps, .apps, .music, .web] {
      let lookup = PhoneCommand.lookup(service, "Blue Jays")
      XCTAssertFalse(lookup.requiresInstalledApp)
      XCTAssertEqual(lookup.detail, "Blue Jays")
    }
    XCTAssertFalse(PhoneCommand.website("www.youtube.com").requiresInstalledApp)
    XCTAssertFalse(PhoneCommand.shortcuts.requiresInstalledApp)
    XCTAssertEqual(PhoneCommand.parse("Search the web for Reddit"), .lookup(.web, "Reddit"))
  }
}
