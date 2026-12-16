import XCTest
@testable import MootLab

final class FeedScrollTests: XCTestCase {
  func testOnlyExplicitFeedsScroll() throws {
    for (phrase, expected) in [
      ("Scroll YouTube Shorts", DeviceCommand.shorts(2)),
      ("Doomscroll YouTube Shorts", .shorts(2)),
      ("Please scroll YouTube Shorts once.", .shorts(1)),
      ("Doom scroll YouTube Shorts three times", .shorts(3)),
      ("Scroll X", .xFeed(2)), ("scroll X 2 times", .xFeed(2)),
      ("Doomscroll X twice", .xFeed(2)), ("Scroll X 1 time", .xFeed(1)),
      ("Scroll X 3 times!", .xFeed(3)),
    ] {
      let command = try XCTUnwrap(DeviceCommand.parse(phrase), phrase)
      XCTAssertEqual(command, expected, phrase)
      XCTAssertTrue(command.valid)
      XCTAssertEqual(LabAction.parse(phrase), .device(command))
      XCTAssertNil(command.arithmetic)
      XCTAssertTrue(command.summary.contains("Switch away to stop."))
      XCTAssertTrue(command.summary.contains("only, up to"))
    }
    XCTAssertEqual(DeviceCommand.shorts(1).app, .youtube)
    XCTAssertEqual(DeviceCommand.xFeed(1).app, .x)
    XCTAssertEqual(DeviceCommand.parse("Open X"), .show(.x))
  }

  func testRejectsCompoundActionsQuestionsAndOutOfBoundsCounts() {
    for phrase in [
      "Scroll X and like it", "Doomscroll YouTube Shorts then subscribe",
      "Scroll X and post", "Scroll X, reply", "Do not scroll X", "Scroll X?",
      "Scroll YouTube", "YouTube Shorts", "Scroll X 0 times", "Scroll X -1 time",
      "Scroll X four times", "Scroll X 4 times", "Scroll X forever",
      "Scroll X twice and scroll X twice", "Scroll X\nlike", "Scroll X\u{202e}",
    ] {
      XCTAssertNil(DeviceCommand.parse(phrase), phrase)
      XCTAssertNil(LabAction.parse(phrase), phrase)
    }
    for count in [Int.min, -1, 0, 4, Int.max] {
      for command in [DeviceCommand.shorts(count), .xFeed(count)] {
        XCTAssertFalse(command.valid)
        let ticket = LabTicket(session: UUID(), nonce: UUID(), action: .device(command), created: Date())
        XCTAssertNil(LabTicket.decode(ticket.encoded, session: ticket.session))
      }
    }
  }
}

extension FeedScrollTests {
  func testNewStableItemIsRequired() {
    let old = FeedEvidence.identity(["Like", "City night ride", "48,389 likes", "0:01"])
    let temporary = FeedEvidence.identity(["Like", "City night ride", "48,390 likes", "0:05"])
    let next = FeedEvidence.identity(["Like", "Forest walk", "5 likes", "0:00"])
    XCTAssertFalse(FeedEvidence.changed(before: old, after: temporary, settled: temporary))
    XCTAssertFalse(FeedEvidence.changed(before: old, after: next, settled: old))
    XCTAssertFalse(FeedEvidence.changed(before: old, after: [], settled: []))
    XCTAssertFalse(FeedEvidence.changed(before: old, after: next.union(old), settled: next.union(old)))
    XCTAssertTrue(FeedEvidence.changed(before: old, after: next, settled: next))
  }
  func testLikeRequiresOneCanonicalPost() throws {
    let command = try XCTUnwrap(DeviceCommand.parse("Like X post https://x.com/Example/status/12345"))
    XCTAssertEqual(command, .likePost(SpecificPost(author: "Example", id: "12345")))
    XCTAssertTrue(command.valid)
    XCTAssertEqual(command.app, .x)
    XCTAssertFalse(DeviceCommand.likePost(SpecificPost(author: "Example", id: "a")).valid)
    for bad in ["Like X post", "Like this tweet", "Scroll X and like everything",
                "Like X post https://x.com/Example/status/12345 and scroll", "Like X post https://x.com/Example/status/12345?x=2"] {
      XCTAssertNil(DeviceCommand.parse(bad))
    }
  }
}

extension FeedScrollTests {
  func testSpeechAndNavigationStayScoped() {
    XCTAssertEqual(SpokenCommand.locales(preferred:["en-CA"], current:"en_CA", supported:["en_US","en_CA"]).first,"en_CA")
    XCTAssertEqual(SpokenCommand.locales(preferred:["en-AU"], current:"en_AU", supported:["en_US"]),["en_US"])
    XCTAssertEqual(SpokenCommand.best("Scroll ex", alternatives:["Scroll X"]), "Scroll X")
    XCTAssertEqual(SpokenCommand.best("Scroll You Tube short", alternatives:[]), "scroll youtube shorts")
    for raw in ["Don't scroll X","Scroll X?", "Text Alex saying scroll ex", "Like this", "Send now", "Note scroll ex"] {
      XCTAssertEqual(SpokenCommand.best(raw, alternatives:["Scroll X", "Open X"]),raw)
    }
    XCTAssertTrue(DeviceCommand.show(.instagram).directNavigation)
    XCTAssertTrue(DeviceCommand.xFeed(2).directNavigation)
    XCTAssertFalse(DeviceCommand.xFeed(5).directNavigation)
    XCTAssertFalse(DeviceCommand.likePost(SpecificPost(author:"Example", id:"42")).directNavigation)
  }
}

extension FeedScrollTests {
  func testTimelineEvidenceWithoutHomeButton() {
    XCTAssertTrue(FeedEvidence.timeline(["For you", "Following", "Other tab"]))
    XCTAssertTrue(FeedEvidence.timeline(["Alex @Example · 4h", "Sam @Example2 • 7m"]))
    XCTAssertFalse(FeedEvidence.timeline(["Following", "Home"]))
    XCTAssertFalse(FeedEvidence.timeline(["@Example · 4h", "@Example · 3h"]))
    XCTAssertFalse(FeedEvidence.timeline(["Messages", "For You", "Following"]))
    XCTAssertFalse(FeedEvidence.timeline([]))
  }
}

extension FeedScrollTests {
  func testHandsFreeFollowUpsStayOnTheLastVerifiedFeed() {
    XCTAssertEqual(LiveCommand.parse("Open X", current: nil), .open(.x))
    XCTAssertEqual(LiveCommand.parse("Scroll.", current: .x), .swipe(.x))
    XCTAssertEqual(LiveCommand.parse("scroll ex", current: nil), .swipe(.x))
    XCTAssertEqual(LiveCommand.parse("Next video", current: .youtube), .swipe(.youtube))
    XCTAssertEqual(LiveCommand.parse("Pause scrolling", current: .youtube), .pause)
    XCTAssertEqual(LiveCommand.parse("Stop listening", current: .x), .stop)
    XCTAssertEqual(LiveCommand.parse("Open Messages", current: .x), .open(.messages))
    XCTAssertNil(LiveCommand.swipe(.messages).target)
    XCTAssertNil(LiveCommand.parse("scroll", current: nil))
    XCTAssertNil(LiveCommand.parse("scroll", current: .messages))
  }

  func testHandsFreeDoesNotPromoteQuestionsOrAmbiguousActions() {
    for phrase in ["Like", "Like it", "like this post", "like this tweet"] {
      XCTAssertEqual(LiveCommand.parse(phrase, current: .x), .likeVisible)
      XCTAssertNil(LiveCommand.parse(phrase, current: .youtube))
      XCTAssertNil(LiveCommand.parse(phrase, current: nil))
    }
    for phrase in ["Like?", "Open X?", "Don't like it", "Scroll and like", "Open X\nlike", "Send now",
                   "Like everything", "Text Alex saying hello and send", "confirm", "open my inbox and reply"] {
      XCTAssertNil(LiveCommand.parse(phrase, current: .x), phrase)
    }
  }
}

extension FeedScrollTests {
  func testOneTopicalVideoWithoutAPostLink() throws {
    let request = "scroll X and like any video that has to do with AI video generation"
    let command = try XCTUnwrap(DeviceCommand.parse(request))
    XCTAssertEqual(command, .likeVideo(.generation))
    XCTAssertTrue(command.valid)
    XCTAssertFalse(command.directNavigation)
    XCTAssertEqual(LiveCommand.parse(request, current: .x), .likeVideo(.generation))
    XCTAssertEqual(DeviceCommand.parse("like one AI video on my timeline"), .likeVideo(.ai))
    for other in ["scroll X and like everything", request + "?", request + " and follow",
                  "don't " + request, "like AI", "open x and like a post", "like any video about AI"] {
      XCTAssertNil(DeviceCommand.parse(other), other)
    }
    XCTAssertTrue(VideoTopic.generation.matches(caption: "New AI video generation model", video: true))
    XCTAssertTrue(VideoTopic.generation.matches(caption: "Try this image-to-video workflow", video: true))
    XCTAssertFalse(VideoTopic.generation.matches(caption: "AI video generation", video: false))
    XCTAssertFalse(VideoTopic.generation.matches(caption: "Sponsored: AI video generator", video: true))
    XCTAssertFalse(VideoTopic.generation.matches(caption: "A new AI coding assistant", video: true))
    XCTAssertFalse(VideoTopic.generation.matches(caption: "not AI generated video", video: true))
  }
}
