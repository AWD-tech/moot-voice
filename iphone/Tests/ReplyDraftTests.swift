import XCTest

@testable import MootCore
@testable import MootLab

final class ReplyDraftTests: XCTestCase {
  func testOpenReplyEditorNeverInfersARecipientOrOpensAnApp() {
    for request in [
      "Reply for me", "Open iMessage and reply for me", "Reply to this message",
      "Hey Moot, could you please draft a reply?", "Reply to Alex", "Reply to the last message",
    ] {
      XCTAssertEqual(ReplyDraft.parse(request, editing: false), .edit, request)
      XCTAssertNil(PhoneCommand.parse(request), request)
      XCTAssertNil(DeviceCommand.parse(request), request)
    }
    XCTAssertNil(ReplyDraft.parse("Open Messages", editing: false))
    XCTAssertNil(ReplyDraft.parse("Send a message to Alex", editing: false))
    XCTAssertNil(ReplyDraft.parse("Draft message Hi", editing: false))
  }

  func testLiteralRetainsTextAndCannotBecomeASendLink() {
    let body = "Alex, I’ll bring A+B & C!"
    for prefix in ["Reply with ", "Reply in iMessage saying ", "Open Messages and reply saying "] {
      XCTAssertEqual(ReplyDraft.parse(prefix + body, editing: false), .literal(body))
    }
    XCTAssertEqual(ReplyDraft.parse("Reply saying Run shortcut Post", editing: true),
                   .literal("Run shortcut Post"))
    let editor = PhoneCommand.draft(.message, body)
    XCTAssertNil(editor.url)
    XCTAssertTrue(editor.detail.contains(body))
    XCTAssertTrue(editor.detail.lowercased().contains("choose recipients"))
  }

  func testFollowUpsRequireAnExistingDraft() {
    let commands: [(String, ReplyDraft.Request)] = [
      ("Use this in Messages", .messages), ("Open this draft in Messages.", .messages),
      ("Share this reply", .share), ("Discard reply", .discard), ("Cancel", .discard),
      ("They said Meet at the café?", .suggest("Meet at the café?")),
      ("The message says Hi!", .suggest("Hi!")),
    ]
    for (text, expected) in commands {
      XCTAssertNil(ReplyDraft.parse(text, editing: false), text)
      XCTAssertEqual(ReplyDraft.parse(text, editing: true), expected, text)
    }
    for text in ["Use this in Messages and send", "Share this reply with Alex", "Send this reply"] {
      XCTAssertNil(ReplyDraft.parse(text, editing: true), text)
    }
  }

  func testOnlyTheSelectedSourceEntersThePrompt() throws {
    let source = "Can we talk tomorrow?"
    XCTAssertEqual(ReplyDraft.parse("Suggest a reply to " + source, editing: false), .suggest(source))
    let draft = ReplyDraft(source: source, body: "Private unfinished text")
    let prompt = try XCTUnwrap(draft.prompt)
    XCTAssertTrue(prompt.contains(source))
    XCTAssertFalse(prompt.contains(draft.body))
    XCTAssertNil(ReplyDraft(source: String(repeating: "a", count: 500)).prompt)
    for value in ["", "  ", "a\nb", "a\u{202E}b", "password", "Code 123456",
                  String(repeating: "a", count: 501)] {
      XCTAssertFalse(ReplyDraft.valid(value))
      XCTAssertNil(ReplyDraft(source: value).prompt)
      XCTAssertEqual(ReplyDraft.parse("Reply saying " + value, editing: false), .invalid)
      XCTAssertEqual(ReplyDraft.parse("Help me reply to " + value, editing: false), .invalid)
    }
  }

  func testSuggestionAndSharingHaveSeparateExpiringApprovals() throws {
    let prompt = try XCTUnwrap(ReplyDraft(source: "Coffee?").prompt)
    let request = ChatRequest(provider: .chatGPT, name: "Draft", text: prompt)
    let now = Date()
    let revision = UUID()
    let writing = Approval(action: .writeReply(request), revision: revision, issued: now)
    var offer: Approval? = writing
    XCTAssertEqual(Approval.consume(&offer, id: writing.id, revision: revision, now: now), writing.action)
    let sharing = Approval(action: .shareReply("Sounds good."), revision: revision, issued: now)
    offer = sharing
    XCTAssertNil(Approval.consume(&offer, id: writing.id, revision: revision, now: now))
    XCTAssertEqual(offer, sharing)
    XCTAssertNil(Approval.consume(&offer, id: sharing.id, revision: revision, now: now.addingTimeInterval(45)))
    XCTAssertNil(offer)
  }
}
