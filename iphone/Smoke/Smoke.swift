import Foundation
import SwiftUI
import UIKit

/// A Mac Catalyst process with in-memory state, no LAN or microphone calls.
@main struct Smoke {
  @MainActor static func main() async throws {
    let defaults = UserDefaults.standard
    defaults.set(false, forKey: "readReplies")
    defaults.set(false, forKey: "interactionSounds")
    try translationDemo()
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
