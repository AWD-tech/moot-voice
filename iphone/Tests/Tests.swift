import XCTest

@testable import MootCore
@testable import MootLab

final class LabTests: XCTestCase {
  func testKeypadMatchesExactLabelsOnly() {
    XCTAssertTrue(CalculatorReadback.isKey("5", label: "Five", identifier: ""))
    XCTAssertTrue(CalculatorReadback.isKey("5", label: "", identifier: "5"))
    XCTAssertTrue(CalculatorReadback.isKey("Multiply", label: "×", identifier: ""))
    XCTAssertFalse(CalculatorReadback.isKey("5", label: "25", identifier: "5"))
    XCTAssertFalse(CalculatorReadback.isKey("5", label: "5%", identifier: ""))
    XCTAssertFalse(CalculatorReadback.isKey("AC", label: "AC", identifier: ""))
  }

  func testCalculatorDisplayUsesExactActiveExpression() {
    XCTAssertTrue(CalculatorReadback.matches(["0"], expected: "0"))
    for values in [["5−5", "0"], ["10"], ["0+"], ["0.0"]] {
      XCTAssertFalse(CalculatorReadback.matches(values, expected: "0"))
    }
    for value in ["5 × 5", "5x5", "5 times 5", "5 multiplied by 5"] {
      XCTAssertTrue(CalculatorReadback.matches([value], expected: "5×5"))
    }
    XCTAssertTrue(CalculatorReadback.matches(["5×5", "25"], expected: "25"))
    XCTAssertTrue(CalculatorReadback.matches(["1,600"], expected: "1600"))
    for values in [["25", "0"], ["125"], ["2,5"], ["25.0"], ["5 × 5"], ["Edit field"], []] {
      XCTAssertFalse(CalculatorReadback.matches(values, expected: "25"))
    }
  }

  func testSpokenCalculation() {
    for spoken in [
      "Okay, can you go into the Calculator app and then multiply five times five?",
      "Open Calculator and multiply 5 by 5", "Calculate 5 × 5", "5 times 5", "5x5",
    ] {
      XCTAssertEqual(DeviceCommand.parse(spoken), .product(5, 5), spoken)
    }
    XCTAssertEqual(DeviceCommand.parse("What’s 25 divided by 5?"), .quotient(25, 5))
    XCTAssertEqual(DeviceCommand.parse("Calculate 3 plus 2"), .sum(3, 2))
    XCTAssertEqual(DeviceCommand.product(5, 5).arithmetic?.result, 25)
    XCTAssertEqual(DeviceCommand.quotient(25, 5).arithmetic?.result, 5)
    for action in [DeviceCommand.product(999, 999), .quotient(25, 5), .sum(23, 19)] {
      XCTAssertTrue(action.valid)
    }
  }
  func testCalculationIsBoundedAndRejectsExtraActions() {
    for unsupported in [
      "Calculate 5 times 5 then send", "Divide 1 by 0", "5 / 2",
      "Multiply 5 plus 5", "2+2+2", "5 times five and pay", "2\n+2",
      "do not open Calculator and multiply 5 by 5", "Calculate 1000 * 12",
    ] {
      XCTAssertNil(DeviceCommand.parse(unsupported), unsupported)
    }
    for bad in [DeviceCommand.quotient(1, 0), .product(Int.max, 2), .quotient(6, 4)] {
      XCTAssertFalse(bad.valid)
      XCTAssertNil(bad.arithmetic)
    }
  }

  let t = Date(timeIntervalSince1970: 100)
  let key = UUID()
  func testRequiresSeparateConsent() throws {
    var session = LabSession(id: key)
    session.propose(.check, now: t)
    let ticket = try XCTUnwrap(session.proposed)
    XCTAssertNil(session.pending)
    session.confirm(UUID(), now: t)
    XCTAssertNil(session.pending)
    session.confirm(ticket.nonce, now: t)
    XCTAssertEqual(session.pending, ticket)
    session.propose(.scroll, now: t)
    XCTAssertNil(session.proposed)
    session.receive("ok", now: t)
    XCTAssertEqual(session.pending, ticket)
    session.receive(ticket.nonce.uuidString + "-ok", now: t)
    XCTAssertNil(session.pending)
    let message = session.report
    session.receive(ticket.nonce.uuidString + "-stop", now: t)
    XCTAssertEqual(session.report, message)
  }
  func testExpiredBeforeReviewAndAfterDispatch() {
    var run = LabSession(id: key)
    run.propose(.read, now: t)
    run.confirm(run.proposed!.nonce, now: t.addingTimeInterval(60))
    XCTAssertNil(run.pending)
    run.propose(.check, now: t)
    run.confirm(run.proposed!.nonce, now: t)
    run.receive(run.pending!.nonce.uuidString + "-ok", now: t.addingTimeInterval(61))
    XCTAssertNil(run.pending)
    XCTAssertFalse(run.report.contains("Verified"))
  }
  func testReplacementAndCancelInvalidateTicket() {
    var run = LabSession(id: key)
    run.propose(.open)
    let id = run.proposed!.nonce
    run.propose(.read)
    run.confirm(id)
    XCTAssertNil(run.pending)
    run.cancel()
    XCTAssertNil(run.proposed)
  }
  func testBindingAndPayload() {
    for action in [LabAction.check, .read, .scroll, .open, .uncheck, .insert("Draft")] {
      let ticket = LabTicket(session: key, nonce: UUID(), action: action, created: t)
      XCTAssertEqual(LabTicket.decode(ticket.encoded, session: key, now: t), ticket)
      XCTAssertNil(LabTicket.decode(ticket.encoded, session: UUID(), now: t))
      XCTAssertNil(LabTicket.decode(ticket.encoded, session: key, now: t.addingTimeInterval(-1)))
    }
    XCTAssertNil(LabTicket.decode("arbitrary", session: key, now: t))
    let bad = LabTicket(session: key, nonce: UUID(), action: .insert("line\nsubmit"), created: t)
    XCTAssertNil(LabTicket.decode(bad.encoded, session: key, now: t))
  }
  func testNoGeneralAutomation() {
    for s in [
      "tap 150 500", "type 1234", "type send\n", "type abc\nxyz", "launch Chrome Beta", "type a@b.com",
      "send it", "open settings",
    ] {
      XCTAssertNil(LabAction.parse(s))
    }
    XCTAssertEqual(LabAction.parse("type Hello Moot"), .insert("Hello Moot"))
  }
}

final class AssistantTests: XCTestCase {
  func testPreservesLiteralAndParsesCorrections() {
    XCTAssertEqual(Request.parse("Note STOP!"), .replace("STOP!"))
    XCTAssertEqual(Request.parse("Add to note Send this."), .append("Send this."))
    XCTAssertEqual(Request.parse("resume task 2"), .resume(2))
    XCTAssertEqual(Request.parse("Slower!"), .slower)
    XCTAssertEqual(Request.parse("Stop."), .stop)
    XCTAssertEqual(Request.parse("What about now?"), .photo)
    XCTAssertEqual(Request.parse("Circle New York"), .locate("New York"))
    XCTAssertEqual(Request.parse("Read screenshot"), .readPhoto)
    XCTAssertEqual(Request.parse("What’s on screen?"), .current)
    XCTAssertEqual(Request.parse("Send her my note"), .guidance)
    XCTAssertEqual(Request.parse("Tap the login button"), .guidance)
  }
  func testQueuedPausedAndFinished() throws {
    var board = Board()
    XCTAssertTrue(board.add("one"))
    XCTAssertTrue(board.add("two"))
    XCTAssertFalse(board.add("  "))
    XCTAssertEqual(board.active?.title, "one")
    let a = board.items[0].id
    let b = board.items[1].id
    board.finish(b)
    XCTAssertEqual(board.active?.id, a)
    XCTAssertTrue(board.resume(b))
    XCTAssertEqual(board.items[0].state, .paused)
    board.finish(b)
    XCTAssertNil(board.active)
    XCTAssertFalse(board.resume(b))
    XCTAssertTrue(board.resume(a))
    XCTAssertTrue(board.add("third"))
    board.finish(a)
    XCTAssertEqual(board.active?.title, "third")
    let saved = try JSONEncoder().encode(board)
    var copy = try JSONDecoder().decode(Board.self, from: saved)
    copy.restore()
    XCTAssertNil(copy.active)
    XCTAssertEqual(copy.items.last?.state, .paused)
    copy.clearFinished()
    XCTAssertEqual(copy.items.count, 1)
  }
  func testDoesNotStartTwoTasks() {
    var b = Board()
    for i in 0..<100 { XCTAssertTrue(b.add("item \(i)")) }
    XCTAssertFalse(b.add("overflow"))
    for task in b.items {
      XCTAssertTrue(b.resume(task.id))
      XCTAssertEqual(b.items.filter { $0.state == .active }.count, 1)
    }
  }
  func testFreshExactAndAmbiguousMatches() {
    let now = Date()
    let snap = Snapshot(
      id: UUID(),
      lines: [.init(text: "Save", bounds: .zero), .init(text: "Save draft", bounds: .zero)],
      created: now)
    XCTAssertTrue(snap.fresh(at: now))
    XCTAssertFalse(snap.fresh(at: now.addingTimeInterval(120)))
    XCTAssertFalse(snap.fresh(at: now.addingTimeInterval(-1)))
    XCTAssertEqual(snap.matches("SAVE").count, 1)
    XCTAssertEqual(snap.matches("sav").count, 2)
    XCTAssertTrue(snap.matches("").isEmpty)
    XCTAssertFalse(Snapshot.canReadAloud("Verification code 183942"))
    XCTAssertFalse(Snapshot.canReadAloud("API key"))
    XCTAssertTrue(Snapshot.canReadAloud("See you at ten."))
  }
  func testApprovalBindsRevisionTimeAndPayload() {
    let time = Date()
    let rev = UUID()
    let original = Approval(action: .share("Exact text"), revision: rev, issued: time)
    var ticket: Approval? = original
    XCTAssertNil(Approval.consume(&ticket, id: UUID(), revision: rev, now: time))
    XCTAssertEqual(
      Approval.consume(&ticket, id: original.id, revision: rev, now: time), original.action)
    XCTAssertNil(Approval.consume(&ticket, id: original.id, revision: rev, now: time))
    ticket = original
    XCTAssertNil(Approval.consume(&ticket, id: original.id, revision: UUID(), now: time))
    XCTAssertNil(ticket)
    ticket = original
    XCTAssertNil(
      Approval.consume(&ticket, id: original.id, revision: rev, now: time.addingTimeInterval(45)))
  }
}

final class RealAppTests: XCTestCase {
  func testNaturalRequestsOnlyOpenTheNamedApp() {
    let requests: [(String, DeviceApp)] = [
      ("launch Chrome", .chrome),
      ("Okay, could you please open up the Google Chrome app for me?", .chrome),
      ("Take me to Git Hub, please.", .github),
      ("Can you switch to Chat GPT?", .chatGPT),
      ("Hey Moot, bring up Chat G P T!", .chatGPT),
      ("Please pull up  Spotify right now.", .spotify),
      ("Go into the YouTube app", .youtube),
      ("Open You Tube Music", .youtubeMusic),
      ("Open the Google Translate app", .googleTranslate),
      ("Launch Apple Translate", .translate),
      ("Go to Google Maps", .googleMaps),
      ("Open Apple Maps", .maps),
      ("Open the App Store", .appStore),
      ("Would you open Weather for me, please?", .weather),
      ("Open Apple Podcasts", .podcasts),
      ("Launch Google Gemini", .gemini),
      ("Open Claude", .claude),
      ("Open Perplexity", .perplexity),
    ]
    for (text, app) in requests {
      XCTAssertEqual(DeviceCommand.parse(text), .show(app), text)
      XCTAssertEqual(LabAction.parse(text), .device(.show(app)), text)
    }
  }

  func testMessagesAndSocialAppsRequireReviewedLaunch() throws {
    let targets: [(DeviceApp, String)] = [
      (.messages, "com.apple.MobileSMS"), (.instagram, "com.burbn.instagram"),
      (.reddit, "com.reddit.Reddit"), (.x, "com.atebits.Tweetie2"),
      (.threads, "com.burbn.barcelona"), (.facebook, "com.facebook.Facebook"),
      (.messenger, "com.facebook.Messenger"), (.tikTok, "com.zhiliaoapp.musically"),
      (.snapchat, "com.toyopagroup.picaboo"), (.discord, "com.hammerandchisel.discord"),
      (.whatsApp, "net.whatsapp.WhatsApp"), (.telegram, "ph.telegra.Telegraph"),
      (.twitch, "tv.twitch"), (.linkedIn, "com.linkedin.LinkedIn"),
    ]
    for (app, bundle) in targets {
      XCTAssertEqual(app.bundle, bundle)
      let request = "Open \(app.rawValue)"
      XCTAssertNil(PhoneCommand.parse(request))
      let action = try XCTUnwrap(LabAction.parse(request))
      XCTAssertEqual(action, .device(.show(app)))
      XCTAssertEqual(action.label, request)
      var session = LabSession(id: UUID())
      session.propose(action)
      let review = try XCTUnwrap(session.proposed)
      XCTAssertNil(session.pending)
      session.confirm(UUID())
      XCTAssertNil(session.pending)
      session.confirm(review.nonce)
      XCTAssertEqual(session.pending?.action, action)
      for unsafe in [app.rawValue, "\(app.rawValue) now", "Open \(bundle)",
        "\(request) and send a message", "\(request)://profile", "\(request)/inbox"] {
        XCTAssertNil(DeviceCommand.parse(unsafe), unsafe)
        XCTAssertNil(LabAction.parse(unsafe), unsafe)
      }
    }
  }

  func testSocialAliasesAreExactAndKeepTheReviewTarget() throws {
    let aliases: [(String, DeviceApp)] = [
      ("Launch Messages", .messages), ("Open iMessage", .messages),
      ("Could you open Apple Messages?", .messages), ("Open I Message", .messages),
      ("Go to Twitter", .x), ("Switch to the X app", .x), ("Launch Instagram Threads", .threads),
      ("Open Facebook Messenger", .messenger), ("Take me to Tik Tok", .tikTok),
      ("Open Whats App for me, please", .whatsApp), ("Launch WhatsApp Messenger", .whatsApp),
      ("Open Snap Chat", .snapchat), ("Open Telegram Messenger", .telegram),
      ("Please open Linked In", .linkedIn),
    ]
    for (text, app) in aliases {
      let action = try XCTUnwrap(LabAction.parse(text))
      XCTAssertEqual(action, .device(.show(app)), text)
      XCTAssertEqual(action.label, "Open \(app.rawValue)")
    }
    for text in [
      "iMessage", "Twitter now", "Read my messages", "Message Alex", "Open a message",
      "Draft message hello", "Send an iMessage", "Open iMessage to Alex", "Open Messages from Sam",
      "Open Twitter and post", "Open X.com", "Go to https://reddit.com", "Open x://home",
      "Open Instagram @name", "Open Whats", "Open WhatsApp Business", "Open Telegram\nSend",
      "Don’t open Facebook", "Show me TikTok", "Open Threads then Reddit", "Open LinkedIn jobs",
    ] {
      XCTAssertNil(DeviceCommand.parse(text), text)
      XCTAssertNil(LabAction.parse(text), text)
    }
    XCTAssertEqual(PhoneCommand.parse("Draft message hello"), .draft(.message, "hello"))
  }

  func testOnlyFixedLaunchTargets() {
    XCTAssertEqual(Set(DeviceApp.allCases.map(\.bundle)).count, DeviceApp.allCases.count)
    XCTAssertEqual(DeviceApp.github.bundle, "com.github.stormbreaker.prod")
    XCTAssertEqual(DeviceApp.chatGPT.bundle, "com.openai.chat")
    XCTAssertEqual(DeviceApp.chrome.bundle, "com.google.chrome.ios")
    XCTAssertEqual(DeviceApp.spotify.bundle, "com.spotify.client")
    XCTAssertEqual(DeviceApp.youtube.bundle, "com.google.ios.youtube")
    for text in [
      "Weather", "Claude", "ChatGPT now", "How do I open Chrome?", "Do not launch Chrome",
      "Open Chrome and YouTube", "Open ChatGPT then type hello", "Open GitHub, send a message",
      "Switch to Spotify and play jazz", "Take me to YouTube Music and subscribe",
      "Open Settings", "Go into Passwords", "Open Wallet", "Please open Health",
      "Launch Messages and send", "Open Mail", "Open my bank", "Open com.google.chrome.ios",
      "Open https://youtube.com", "Open Chrome\n", "Open\u{202E} Chrome", "Open Chrome\t",
      "Open YouTube\u{2028}launch Chrome", "Open Chrome://settings", "Open Chrome Beta",
    ] {
      XCTAssertNil(DeviceCommand.parse(text), text)
      XCTAssertNil(LabAction.parse(text), text)
    }
  }

  func testAllowlistedOperationsRoundTrip() {
    for target in DeviceApp.allCases {
      let operation = DeviceCommand.show(target)
      XCTAssertTrue(operation.valid)
      XCTAssertEqual(DeviceCommand.parse(operation.summary), operation)
    }
    for page in DeviceCommand.Page.allCases { XCTAssertTrue(DeviceCommand.clock(page).valid) }
    XCTAssertTrue(DeviceCommand.sum(1, 999).valid)
    XCTAssertEqual(LabAction.parse("Calculate 23 plus 19"), .device(.sum(23, 19)))
    XCTAssertEqual(LabAction.parse("Show stopwatch"), .device(.clock(.stopwatch)))
    XCTAssertEqual(LabAction.parse("Open Safari"), .device(.show(.safari)))
    XCTAssertNil(LabAction.parse("Open Messages and send"))
    XCTAssertNil(LabAction.parse("Open com.apple.mobiletimer"))
  }
  func testUntrustedTicketsFailValidation() {
    let id = UUID()
    let date = Date()
    for action in [DeviceCommand.sum(-1, 2), .sum(4, 0), .sum(Int.max, 7)] {
      let t = LabTicket(session: id, nonce: UUID(), action: .device(action), created: date)
      XCTAssertNil(LabTicket.decode(t.encoded, session: id, now: date))
    }
    for bad in [
      "calculate 1 + 0", "Calculate 9 + 3 and send", "open Wallet", "delete all",
      "Open Maps then Safari",
    ] {
      XCTAssertNil(DeviceCommand.parse(bad))
    }
  }
}
