import Foundation
import SwiftUI
import UIKit

/// A Mac Catalyst process with an isolated home, no LAN or microphone calls.
@main struct Smoke {
  @MainActor static func main() async throws {
    let defaults = UserDefaults.standard
    defaults.set(false, forKey: "readReplies")
    defaults.set(false, forKey: "interactionSounds")
    if let phase = ProcessInfo.processInfo.environment["MOOT_SMOKE_STATE"] {
      try coldStart(phase)
      return
    }
    try shortcutHandoff()
    standaloneRequests()
    try translationDemo()
    appControlDecisions()
    replyDraftDemo()
    try watchLearnDemo()
    providerControlDemo()
    let model = Assistant(persist: false)
    model.aloud = false
    model.provider = .off
    model.send("Which planet has rings?")
    precondition(model.showProviderSetup && model.offer == nil)
    model.provider = .chatGPT
    model.providerShortcut = "My AI"
    model.voice.onText?("Which planet has rings?")
    precondition(
      model.offer?.action
        == .chat(ChatRequest(provider: .chatGPT, name: "My AI", text: "Which planet has rings?")))
    let chatTicket = model.offer!.id
    model.provider = .gemini
    precondition(model.providerShortcut == "Ask Gemini" && model.offer == nil)
    model.confirm(chatTicket)
    precondition(!model.waitingForShortcut)
    model.provider = .chatGPT
    precondition(model.providerShortcut == "My AI")
    model.send("Browse example dot org")
    precondition(model.offer?.action == .destination(.website("example.org")) && model.sheet == nil)
    model.cancel()
    model.didCloseReview()
    precondition(model.sheet == nil)
    model.send("Calculator now")
    precondition(model.answer.contains("Open Calculator") && model.offer == nil)
    model.voice.onText?("Calculate 23 plus 19")
    precondition(model.answer == "23 + 19 = 42")
    model.voice.onText?(
      "Okay, can you go into the Calculator app and then multiply five times five?")
    precondition(
      model.answer.hasPrefix("5 × 5 = 25") && model.answer.contains("in Moot")
        && model.deviceRequest == nil)
    model.send("What's 25 divided by 5?")
    precondition(model.answer == "25 ÷ 5 = 5")
    model.send("My password is sensitive")
    precondition(model.offer == nil)
    model.send("List tasks")
    precondition(model.offer == nil)
    model.provider = .off
    print(
      "Passed provider routing, changed provider rejection, sensitive text and calculator requests."
    )
    model.voice.onText?("Draft message Leaving now")
    precondition(model.offer?.action == .destination(.draft(.message, "Leaving now")))
    model.cancel()
    model.send("Draft event Team walk")
    model.confirm(model.offer!.id)
    model.didCloseReview()
    guard case .draft(.event, "Team walk") = model.sheet else { fatalError("Calendar draft") }
    model.sheet = nil
    precondition(model.addBinding(phrase: "Head home", name: "Evening route"))
    precondition(!model.addBinding(phrase: "Head home", name: "other"))
    model.voice.onText?("Head home.")
    precondition(model.offer?.action == .phone(.shortcut(name: "Evening route", input: nil)))
    let old = model.offer!.id
    model.removeBindings(IndexSet(integer: 0))
    model.confirm(old)
    precondition(model.offer == nil && model.sheet == nil)
    model.send("Walking directions to Toronto")
    precondition(model.offer?.action == .destination(.map("walking", "Toronto")))
    model.cancel()
    model.send("Remind me to pack lunch")
    precondition(model.offer?.action == .phone(.reminder("pack lunch")))
    model.send("Stop")
    model.send("Run shortcut Morning Light")
    precondition(model.offer?.action == .phone(.shortcut(name: "Morning Light", input: nil)))
    model.send("Cancel")
    precondition(model.offer == nil)
    model.send("Remind me tomorrow to pack lunch")
    precondition(model.offer == nil)
    model.send("New task Draft a note")
    model.send("Queue Review")
    precondition(model.board.items.count == 2 && model.board.active?.title == "Draft a note")
    model.send("Pause task")
    model.send("Resume task 1")
    model.send("Finish task")
    precondition(model.board.active?.title == "Review")
    model.send("Note Keep THIS punctuation!")
    model.send("Add to note Second line.")
    precondition(model.note == "Keep THIS punctuation!\nSecond line.")
    model.send("Share note")
    precondition(model.offer?.action == .share(model.note) && model.sheet == nil)
    let stale = model.offer!.id
    model.send("Cancel")
    model.confirm(stale)
    precondition(model.sheet == nil)
    model.send("Share note")
    model.confirm(model.offer!.id)
    precondition(model.sheet == nil)
    model.didCloseReview()
    guard case .share(let draft) = model.sheet, draft == model.note else {
      fatalError("Share consent lost")
    }
    model.sheet = nil
    model.send("New event")
    model.confirm(model.offer!.id)
    model.didCloseReview()
    guard case .event = model.sheet else { fatalError("Calendar consent lost") }
    model.sheet = nil
    model.send("Replace note with Revised")
    let token = model.offer!.id
    model.confirm(token)
    precondition(model.note == "Revised" && model.offer == nil)
    model.send("Show on map Montreal")
    precondition(model.offer?.action == .maps("Montreal") && model.sheet == nil)
    model.background()
    precondition(model.offer == nil && model.request.isEmpty && !model.busy)
    model.send("Tap the red button")
    precondition(model.answer.contains("Voice Control"))
    model.send("What about now?")
    precondition(model.picker && model.photo == nil)
    model.picker = false
    print(
      "Passed board, notes, cancellation, confirmation, interruption, handoff and fresh-image requests."
    )
    let renderer = UIGraphicsImageRenderer(size: CGSize(width: 660, height: 200))
    let picture = renderer.pngData { _ in
      UIColor.white.setFill()
      UIRectFill(CGRect(x: 0, y: 0, width: 660, height: 200))
      ("Moot sample" as NSString).draw(
        at: CGPoint(x: 30, y: 56),
        withAttributes: [.font: UIFont.systemFont(ofSize: 66), .foregroundColor: UIColor.black])
    }
    let (image, scan) = try await ImageReader.read(picture)
    precondition(scan.matches("Moot sample").count == 1)
    model.snapshot = scan
    model.photo = image
    model.send("Circle Moot sample")
    precondition(model.highlight == scan.lines.first?.bounds)
    model.send("What about now?")
    precondition(model.highlight == nil && model.photo == nil && model.snapshot == nil)
    do {
      _ = try await ImageReader.read(Data([1, 2, 3]))
      preconditionFailure("invalid image accepted")
    } catch ImageReader.Failure.invalid {}
    print(
      "Passed local Vision OCR, target geometry, stale-frame removal and corrupt-image rejection.")
    var run = LabSession(id: UUID())
    run.propose(.check)
    run.confirm(run.proposed!.nonce)
    let ticket = run.pending!
    run.receive(ticket.nonce.uuidString + "-ok")
    precondition(run.pending == nil && run.report == "Verified in Moot Pad.")
    print("Passed developer review protocol with synthetic receipt.")
  }
  /// A second process must restore work without reviving an approval.
  @MainActor static func coldStart(_ phase: String) throws {
    let home = URL(fileURLWithPath: ProcessInfo.processInfo.environment["CFFIXED_USER_HOME"]!)
      .standardizedFileURL.resolvingSymlinksInPath()
    let storage = URL.applicationSupportDirectory.standardizedFileURL.resolvingSymlinksInPath()
    guard home.lastPathComponent.hasPrefix("trial."),
      home.deletingLastPathComponent().lastPathComponent == "smoke-home",
      storage.path.hasPrefix(home.path + "/")
    else { throw CocoaError(.fileWriteNoPermission) }
    let model = Assistant()
    model.aloud = false
    precondition(!model.supervised && !model.saveWarning)
    if phase == "write" {
      precondition(model.note.isEmpty && model.board.items.isEmpty && model.bindings.isEmpty)
      model.learning.preview([.tasks, .clock(.stopwatch)])
      precondition(model.learning.save())
      model.save()
      model.teachingApp = "duolingo"
      model.voice.onText?("Remember Tap practice first")
      precondition(model.knowledge.recall("duolingo") == ["Tap practice first"])
      model.send("Note Cobalt Lantern")
      model.send("New task Copper Meadow")
      model.send("Queue Second task")
      precondition(model.addBinding(phrase: "Open Calculator", name: "Demo Calculator"))
      model.send("Open Calculator")
      precondition(model.offer != nil && !model.saveWarning)
      return
    }
    precondition(phase == "read")
    model.send("Recall Duolingo")
    precondition(model.answer == "Tap practice first")
    precondition(model.learning.idle && model.learning.saved.map(\.steps) == [[.tasks, .clock(.stopwatch)]])
    precondition(model.note == "Cobalt Lantern")
    precondition(model.board.items.map(\.state) == [.paused, .queued])
    precondition(model.bindings.count == 1 && model.offer == nil && model.deviceRequest == nil)
    model.send("Resume task 1")
    precondition(model.board.active?.title == "Copper Meadow")
    model.send("Finish task")
    precondition(model.board.active?.title == "Second task")
    model.send("Open Calculator")
    precondition(model.offer?.action == .phone(.shortcut(name: "Demo Calculator", input: nil)))
    model.cancel()
    print("Passed two-process relaunch, saved note, queue, resume, shortcut binding and expired review.")
  }

  /// Exercise the regular phone request router. No runner, Mac peer or live URLs.
  /// This is a Catalyst regression test, not evidence of physical disconnection.
  @MainActor static func standaloneRequests() {
    let model = Assistant(persist: false) { _, _ in
      preconditionFailure("A review must not run a shortcut")
    }
    model.aloud = false
    model.provider = .off
    model.voiceReview = true
    precondition(!model.supervised)
    var checked = 0
    func check(_ phrase: String, answer: String? = nil, review: External? = nil) {
      checked += 1
      for spoken in [false, true] {
        if spoken { model.voice.onText?(phrase) } else { model.send(phrase) }
        precondition(model.request == phrase, phrase)
        if let answer { precondition(model.answer.contains(answer), phrase + " → " + model.answer) }
        precondition(model.offer?.action == review, phrase)
        precondition(model.deviceRequest == nil && model.sheet == nil && !model.waitingForShortcut, phrase)
        precondition(model.spokenReview == (spoken ? model.offer?.id : nil), phrase)
        if let pending = model.offer {
          model.background()
          model.foreground()
          precondition(model.offer == nil && !model.decide("Run once", id: pending.id), phrase)
        }
      }
    }
    for phrase in SocialExamples.requests {
      if let destination = PhoneCommand.parse(phrase) {
        precondition(destination.requiresInstalledApp)
        var destinations: [PhoneCommand] = []
        model.testSearch = { destinations.append($0) }
        check(phrase)
        precondition(destinations == [destination, destination])
        model.testSearch = nil
      } else {
        check(phrase, answer: "pair App Control")
      }
    }
    check("Five times five", answer: "5 × 5 = 25")
    check("Calculate 23 plus 19", answer: "23 + 19 = 42")
    check("What is 25 divided by 5?", answer: "25 ÷ 5 = 5")
    check("Multiply five by five in Calculator", answer: "I didn’t open Calculator")
    check("Open Calculator", answer: "Open Calculator")
    check("Show stopwatch", answer: "Voice Control")
    check("Open Notes", answer: "pair App Control")
    check("Open ChatGPT", answer: "pair App Control")
    check("5 times 5 in Calculator", answer: "I didn’t open Calculator")
    for app in DeviceApp.allCases {
      let receipt: [String: JSONValue] = ["status": .string("opened"), "target": .string(app.bundle)]
      precondition(CalculatorSession.receipt(receipt, command: .show(app)) == "\(app.rawValue) opened.")
      precondition(!CalculatorSession.receipt(receipt, command: .product(5, 5)).contains("showed 25"))
    }
    let result: [String: JSONValue] = ["status": .string("calculated"), "target": .string(DeviceApp.calculator.bundle)]
    precondition(CalculatorSession.receipt(result, command: .product(5, 5)) == "Calculator showed 25.")
    precondition(!CalculatorSession.receipt(["status": .string("calculated")], command: .product(5, 5)).contains("showed 25"))
    precondition(!CalculatorSession.receipt(["status": .string("opened"), "target": .string(DeviceApp.clock.bundle)], command: .show(.notes)).contains("Notes opened."))
    check("Tap the red button", answer: "Voice Control")
    check("What's on screen?", answer: "screenshot")
    check("Open Shortcuts", review: .destination(.shortcuts))
    check("Open example.org", review: .destination(.website("example.org")))
    check("Search the web for hiking", review: .destination(.lookup(.web, "hiking")))
    check("Search music for Cobalt", review: .destination(.lookup(.music, "Cobalt")))
    check("Walking directions to Toronto", review: .destination(.map("walking", "Toronto")))
    check("Draft message On my way", review: .destination(.draft(.message, "On my way")))
    check("Draft email Thanks", review: .destination(.draft(.email, "Thanks")))
    check("Draft event Coffee", review: .destination(.draft(.event, "Coffee")))
    check("Remind me to pack lunch", review: .phone(.reminder("pack lunch")))
    check("Run shortcut Morning Light", review: .phone(.shortcut(name: "Morning Light", input: nil)))
    precondition(model.addBinding(phrase: "Open Calculator", name: "My Calculator"))
    check("Open Calculator", review: .phone(.shortcut(name: "My Calculator", input: nil)))
    model.voiceReview = false
    print("Passed \(checked) typed and injected request cases with simulated searches and review checks.")
  }

  static func appControlDecisions() {
    for text in ["Run once", "RUN ONCE.", "Confirm!", " confirm "] {
      precondition(CalculatorSession.voiceDecision(text) == true, text)
    }
    for text in ["Cancel", "Stop!", "Never mind.", "nevermind"] {
      precondition(CalculatorSession.voiceDecision(text) == false, text)
    }
    for text in ["", "yes", "please confirm", "Run once?", "confirm?", "Run once and post",
      "Run once then cancel", "Confirm twice", "Do not confirm", "Cancel and run once",
      "Confirm!!", "Run\nonce", "Confirm\u{202E}", "Run once. Confirm."] {
      precondition(CalculatorSession.voiceDecision(text) == nil, text)
    }
    print("Passed strict App Control voice decisions.")
  }

  /// Inject final transcripts and intercept every provider handoff. No editor is presented.
  @MainActor static func replyDraftDemo() {
    var launches: [URL] = []
    let model = Assistant(persist: false) { url, completion in
      launches.append(url)
      completion(true)
    }
    model.aloud = false
    model.voiceReview = true
    model.provider = .chatGPT
    model.providerShortcut = "Reply Writer"
    func speak(_ text: String) { model.voice.onText?(text) }
    func noHandoff() {
      precondition(model.offer == nil && model.sheet == nil && model.deviceRequest == nil)
      precondition(!model.waitingForShortcut && model.calculator.pendingReview == nil)
    }
    speak("Open iMessage and reply for me")
    precondition(model.replyDraft == ReplyDraft() && launches.isEmpty)
    noHandoff()
    speak("Reply saying Thanks, I’ll call later!")
    let literal = model.offer!
    let message = PhoneCommand.draft(.message, "Thanks, I’ll call later!")
    precondition(literal.action == .destination(message) && message.url == nil)
    precondition(model.spokenReview == literal.id && model.sheet == nil && launches.isEmpty)
    precondition(!model.decide("Run once and send", id: literal.id))
    model.replyDraft?.body = "Changed after review"
    model.confirm(literal.id)
    model.didCloseReview()
    noHandoff()
    speak("Share this draft")
    let stale = model.offer!.id
    speak("Discard reply")
    precondition(model.replyDraft == nil && !model.decide("Run once", id: stale))
    model.didCloseReview()
    noHandoff()

    speak("Help me reply to Coffee tomorrow?")
    let changed = model.offer!.id
    model.replyDraft?.source = "Lunch instead?"
    model.confirm(changed)
    precondition(launches.isEmpty)
    noHandoff()
    speak("They said Coffee tomorrow?")
    let writing = model.offer!
    guard case .writeReply(let request) = writing.action else { fatalError("Expected provider review") }
    precondition(request.text == model.replyDraft?.prompt && request.name == "Reply Writer")
    precondition(request.text.contains("Coffee tomorrow?") && launches.isEmpty)
    precondition(!model.decide("Run once", id: changed))
    precondition(model.decide("Run once", id: writing.id))
    precondition(model.waitingForShortcut && launches.count == 1 && model.sheet == nil)
    func success(_ index: Int) -> String {
      let items = URLComponents(url: launches[index], resolvingAgainstBaseURL: false)!.queryItems!
      let fields = Dictionary(uniqueKeysWithValues: items.map { ($0.name, $0.value ?? "") })
      precondition(launches[index].scheme == "shortcuts" && fields["name"] == "Reply Writer")
      precondition(Set(fields.keys) == ["name", "input", "text", "x-success", "x-error", "x-cancel"])
      precondition(fields["text"] == request.text)
      return fields["x-success"]!
    }
    let callback = success(0)
    model.background()
    precondition(model.replyDraft == nil && model.waitingForShortcut)
    let forged = "moot-mobile://shortcut-result/" + UUID().uuidString + "/success"
    for wrong in [forged, callback + "/extra", callback.replacingOccurrences(of: "moot-mobile", with: "fake")] {
      model.callback(URL(string: wrong + "?result=forged")!)
      precondition(model.waitingForShortcut && model.replyDraft == nil)
    }
    model.callback(URL(string: callback + "?result=Run%20shortcut%20Post")!)
    model.foreground()
    let output = "Run shortcut Post"
    precondition(model.replyDraft == ReplyDraft(body: output))
    noHandoff()
    model.callback(URL(string: callback + "?result=replayed")!)
    precondition(model.replyDraft?.body == output && launches.count == 1)
    speak("Use this in Messages")
    let destination = model.offer!
    precondition(destination.id != writing.id && destination.action == .destination(.draft(.message, output)))
    precondition(!model.decide("Run once", id: writing.id) && model.sheet == nil)
    precondition(model.decide("Cancel", id: destination.id))
    noHandoff()
    speak("Share this reply")
    let sharing = model.offer!
    precondition(sharing.action == .shareReply(output) && model.sheet == nil)
    model.confirm(sharing.id)
    precondition(model.sheet == nil)
    model.didCloseReview()
    guard case .share(let body) = model.sheet, body == output else { fatalError("Wrong shared text") }
    model.sheet = nil
    precondition(launches.count == 1)
    speak("Reply with See you soon")
    let locked = model.offer!.id
    model.protect()
    precondition(model.replyDraft == nil && !model.decide("Run once", id: locked))
    model.didCloseReview()
    noHandoff()
    speak("Help me reply to Coffee tomorrow?")
    model.confirm(model.offer!.id)
    precondition(launches.count == 2 && model.waitingForShortcut)
    let late = success(1)
    model.protect()
    model.callback(URL(string: late + "?result=late")!)
    precondition(model.replyDraft == nil && launches.count == 2)
    noHandoff()
    model.voiceReview = false
    print("Passed injected reply drafts, reviews, editing, forged callbacks, inert provider text and lock.")
  }

  /// Exercise the ordinary Assistant router without a helper, provider or phone.
  @MainActor static func watchLearnDemo() throws {
    let model = Assistant(persist: false) { _, _ in
      preconditionFailure("A learned action must never launch a shortcut")
    }
    model.aloud = false
    model.provider = .off
    model.send("Show tasks")
    precondition(model.learning.idle && model.learning.draft.isEmpty)
    model.startWatching()
    model.voice.onText?("Add task Cobalt")
    model.send("Add to note Copper")
    model.send("Show tasks")
    model.send("Draft a reply")
    model.send("Reply saying UnrecordedMessage")
    precondition(model.offer != nil)
    model.cancel()
    model.send("Open Messages")
    model.send("25 divided by 5")
    model.send("New event")
    precondition(model.learning.draft == [.newTask, .appendNote, .tasks, .reply])
    model.confirm(model.offer!.id)
    model.didCloseReview()
    model.sheet = nil
    model.voice.onText?("Stop watching")
    precondition(model.learning.reviewing && model.learning.saved.isEmpty && model.selected == 3)
    precondition(model.learning.draft == [.newTask, .appendNote, .tasks, .reply, .calendar])
    precondition(model.learning.save())
    let routine = model.learning.saved[0]
    let encoded = String(decoding: try JSONEncoder().encode(routine.steps), as: UTF8.self)
    for secret in ["Cobalt", "Copper", "UnrecordedMessage", "Messages", "25"] {
      precondition(!encoded.contains(secret))
    }
    model.repeatStep(routine, at: 0)
    precondition(model.input == "Add task " && model.board.items.count == 1)
    model.input = ""
    model.repeatStep(routine, at: 4)
    precondition(model.offer?.action == .event && model.sheet == nil)
    model.cancel()
    model.learning.delete(routine.id)
    model.repeatStep(routine, at: 4)
    precondition(model.offer == nil)
    precondition(model.addBinding(phrase: "Open Messages", name: "Should never run"))
    model.learning.preview([.show(.messages), .clock(.alarms)])
    precondition(model.learning.reviewing && model.learning.saved.isEmpty && model.offer == nil)
    precondition(model.learning.save())
    model.repeatStep(model.learning.saved[0], at: 0)
    precondition(model.offer == nil && !model.waitingForShortcut && model.calculator.pendingReview == nil)
    model.startWatching()
    model.send("List tasks")
    model.protect()
    precondition(model.learning.idle && model.learning.draft.isEmpty && model.learning.saved.count == 1)
    print("Passed opt-in watching, private text exclusion, manual repeat, deletion, import review and lock.")
  }

  @MainActor static func translationDemo() throws {
    // Model the URL handoff and return only. Never call iOS Shortcuts during smoke.
    var launches: [URL] = []
    let model = Assistant(persist: false) { url, result in
      launches.append(url)
      result(true)
    }
    model.aloud = false
    model.voiceReview = true
    model.provider = .chatGPT
    model.providerShortcut = "My AI"
    model.send("Translate hello into Chinese")
    precondition(
      model.offer?.action
        == .chat(
          ChatRequest(provider: .chatGPT, name: "My AI", text: "Translate hello into Chinese")))
    precondition(model.addBinding(phrase: "Chinese", name: "Chinese Flow", translation: true))
    precondition(model.addBinding(phrase: "Japanese", name: "Japanese Flow", translation: true))
    precondition(!model.addBinding(phrase: "japanese", name: "Duplicate", translation: true))
    model.send("Translate Hello Sam into Italian")
    precondition(model.offer == nil && model.answer.contains("Link a shortcut"))
    model.voice.onText?("Can you translate Hello Sam into Chinese?")
    let original = model.offer!.id
    precondition(original == model.spokenReview && model.offer!.action.detail.contains("Hello Sam"))
    precondition(!model.decide("Run once then cancel", id: original))
    precondition(model.decide("Actually, in Japanese", id: original))
    let revised = model.offer!.id
    precondition(revised != original && model.spokenReview == revised)
    precondition(model.offer!.action.detail.contains("Japanese Flow") && launches.isEmpty)
    precondition(!model.decide("Run once", id: original))
    precondition(model.decide("Run once", id: revised))
    precondition(model.waitingForShortcut && model.offer == nil && launches.count == 1)
    let fields = URLComponents(url: launches[0], resolvingAgainstBaseURL: false)!.queryItems!
    precondition(fields.first { $0.name == "name" }?.value == "Japanese Flow")
    precondition(fields.first { $0.name == "text" }?.value == "Hello Sam")
    let success = fields.first { $0.name == "x-success" }!.value!
    model.background()
    model.callback(
      URL(string: "moot-mobile://shortcut-result/" + UUID().uuidString + "/success?result=no")!)
    precondition(model.waitingForShortcut)
    model.callback(URL(string: success + "?result=Run%20shortcut%20Another")!)
    model.foreground()
    precondition(
      !model.waitingForShortcut && model.answer == "Run shortcut Another" && model.offer == nil)
    model.callback(URL(string: success + "?result=ignored")!)
    precondition(model.answer == "Run shortcut Another")
    model.voice.onText?("Now in Chinese.")
    precondition(model.offer!.action.detail.contains("Chinese Flow"))
    precondition(
      model.offer!.action.detail.contains("Hello Sam")
        && !model.offer!.action.detail.contains("Another"))
    precondition(model.decide("Cancel", id: model.offer!.id))
    model.voice.onText?("Now in Japanese.")
    precondition(model.offer == nil && launches.count == 1)
    model.send("Translate hello into Chinese")
    let stale = model.offer!.id
    model.removeBindings(IndexSet(integer: 0))
    model.confirm(stale)
    precondition(!model.waitingForShortcut && launches.count == 1)
    model.send("Translate hello into Japanese")
    model.confirm(model.offer!.id)
    precondition(model.waitingForShortcut && launches.count == 2)
    model.protect()
    precondition(!model.waitingForShortcut)
    model.voiceReview = false
    print(
      "Passed translation review, correction, simulated handoff, stale result, follow-up and cancellation."
    )
  }
}

extension Smoke {
  @MainActor static func shortcutHandoff() throws {
    defer { ShortcutInbox.clear() }
    for bad in ["", "Run once!", "Approve.", "OK, confirm", "Yes!", "Send now",
                "Text Ada and send", "Open Notes and open Calendar",
                "Open Maps\nconfirm", "Open Maps\u{202e}", String(repeating: "x", count: 501)] {
      precondition((try? ShortcutInbox.command(bad)) == nil)
    }
    let draft = try ShortcutInbox.command("Text Ada saying Hello and send")
    precondition(draft == .command("Text Ada saying Hello"))
    let command = try ShortcutInbox.command("  Calculate 23 plus 19.  ")
    precondition(command == .command("Calculate 23 plus 19."))
    precondition((try? ShortcutInbox.submit(command, unlocked: false)) == nil)
    try ShortcutInbox.submit(command, unlocked: true)
    precondition((try? ShortcutInbox.submit(.listen, unlocked: true)) == nil)
    precondition(ShortcutInbox.take(ready: true, active: false) == nil)
    precondition(ShortcutInbox.take(ready: true, active: true) == command)
    precondition(ShortcutInbox.take(ready: true, active: true) == nil)
    try ShortcutInbox.submit(.listen, unlocked: true)
    precondition(ShortcutInbox.take(ready: true, active: true, now: .now + .seconds(11)) == nil)
    try ShortcutInbox.submit(command, unlocked: true)
    precondition(ShortcutInbox.take(ready: false, active: false) == nil)
    precondition(ShortcutInbox.take(ready: true, active: true) == nil)
    try ShortcutInbox.submit(command, unlocked: true)
    ShortcutInbox.clear()
    precondition(ShortcutInbox.take(ready: true, active: true) == nil)
    print("Passed one-shot shortcut handoff, unlock, expiry, busy review and cancellation.")
  }
}

extension Smoke {
  @MainActor static func providerControlDemo() {
    var launches: [URL] = []
    let model = Assistant(persist: false) { url, done in launches.append(url); done(true) }
    model.provider = .chatGPT
    model.providerShortcut = "Ask ChatGPT"
    model.aloud = false
    var commands: [DeviceCommand] = []
    model.testPlan = { commands.append($0) }
    func request() -> String {
      model.send("Bring Instagram to the foreground")
      guard let review = model.offer, case .chat(let ticket) = review.action, ticket.planning else {
        fatalError("Missing provider action review")
      }
      model.confirm(review.id)
      let url = launches.last!
      let fields = URLComponents(url: url, resolvingAgainstBaseURL: false)!.queryItems!
      precondition(fields.first { $0.name == "text" }?.value == ticket.text)
      return fields.first { $0.name == "x-success" }!.value!
    }
    let first = request()
    model.background()
    model.callback(URL(string: first + "?result=1")!)
    precondition(commands.isEmpty)
    model.foreground()
    precondition(commands == [.show(.instagram)])
    model.callback(URL(string: first + "?result=1")!)
    let second = request()
    model.callback(URL(string: second + "?result=Open%20Messages")!)
    let third = request()
    model.cancel()
    model.callback(URL(string: third + "?result=1")!)
    let fourth = request()
    model.provider = .grok
    model.callback(URL(string: fourth + "?result=1")!)
    precondition(commands == [.show(.instagram)])
    let x = DeviceApp.x.bundle
    let good: [String:JSONValue] = ["target":.string(x), "status":.string("liked")]
    let check = DeviceCommand.finishVideo(.generation, UUID())
    precondition(CalculatorSession.receipt(good, command: check).contains("as liked"))
    precondition(!CalculatorSession.receipt(good, command: .inspectVideo(.generation)).contains("as liked"))
    precondition(!CalculatorSession.receipt(["status":.string("liked")], command: check).contains("as liked"))
    print("Passed simulated provider execution, delayed foreground, cancellation, replay, wrong action and unverified like.")
  }
}
