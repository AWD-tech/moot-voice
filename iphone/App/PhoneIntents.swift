import AppIntents
import Foundation
import UIKit

/// A foreground handoff, never a queue of actions to replay after unlock.
@MainActor enum ShortcutInbox {
  enum Request: Equatable {
    case listen
    case command(String)
  }
  enum Failure: LocalizedError {
    case invalid, busy
    var errorDescription: String? {
      switch self {
      case .invalid: "Ask for one new command. Use Moot directly to send or confirm."
      case .busy: "Unlock your iPhone and finish the current request in Moot first."
      }
    }
  }
  static let opened = Notification.Name("MootShortcutOpened")
  private static var pending: (request: Request, deadline: ContinuousClock.Instant)?
  private static var expiry: Task<Void, Never>?

  // A shortcut can receive another action's output. It cannot answer a review,
  // submit a send request or turn a list of instructions into a sequence.
  static func command(_ raw: String) throws -> Request {
    let text = raw.trimmingCharacters(in: .whitespaces)
    guard PhoneCommand.safe(text), !text.contains(";") else { throw Failure.invalid }
    // A complete addressed draft can enter the manual editor path only.
    // Drop a trailing send request before handing the command to the router.
    if let message = DirectMessage.parse(text) {
      guard case .draft(let name, let body, _) = message else { throw Failure.invalid }
      let draft = "Text \(name) saying \(body)"
      guard DirectMessage.parse(draft) == .draft(name: name, body: body, sendRequested: false)
      else { throw Failure.invalid }
      return .command(draft)
    }
    let words = text.lowercased().split { !$0.isLetter && !$0.isNumber }.joined(separator: " ")
    guard !words.isEmpty,
      words.range(of: #"\b(?:run once|confirm|approve|send|then)\b"#, options: .regularExpression) == nil,
      words.range(of: #"^(?:(?:ok|okay|hey moot|moot|please) )*(?:yes|no|cancel|never mind|nevermind|do it|proceed|run it|allow|deny)$"#, options: .regularExpression) == nil,
      text.range(of: #"(?i)(?:\band\b|[.!?,])\s*(?:please\s+)?(?:open|launch|show|switch|run|tap|click|press|start|add|delete|message|text|share|post|call)\b"#, options: .regularExpression) == nil
    else { throw Failure.invalid }
    return .command(text)
  }

  static func submit(_ request: Request, unlocked: Bool) throws {
    try Task.checkCancellation()
    guard unlocked else { throw Failure.busy }
    if let pending, pending.deadline > .now { throw Failure.busy }
    clear()
    let deadline = ContinuousClock.now + .seconds(10)
    pending = (request, deadline)
    expiry = Task {
      do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
      if pending?.deadline == deadline { clear() }
    }
    NotificationCenter.default.post(name: opened, object: nil)
  }

  static func take(ready: Bool, active: Bool, now: ContinuousClock.Instant = .now) -> Request? {
    guard let item = pending else { return nil }
    guard ready, now < item.deadline else {
      clear()
      return nil
    }
    guard active else { return nil }
    clear()
    return item.request
  }

  static func clear() {
    pending = nil
    expiry?.cancel()
    expiry = nil
  }
}

struct TalkToMoot: AppIntent {
  static var title: LocalizedStringResource = "Talk to Moot"
  static var description = IntentDescription("Open Moot for one spoken request.")
  static var openAppWhenRun: Bool = true
  static var authenticationPolicy: IntentAuthenticationPolicy = .requiresLocalDeviceAuthentication
  @MainActor func perform() async throws -> some IntentResult {
    try ShortcutInbox.submit(.listen, unlocked: UIApplication.shared.isProtectedDataAvailable)
    return .result()
  }
}

struct AskMoot: AppIntent {
  static var title: LocalizedStringResource = "Ask Moot"
  static var description = IntentDescription("Unlock and open Moot with one request. Review any proposed action in Moot.")
  static var openAppWhenRun: Bool = true
  static var authenticationPolicy: IntentAuthenticationPolicy = .requiresLocalDeviceAuthentication

  @Parameter(title: "Request", requestValueDialog: "What would you like Moot to do?")
  var request: String

  @MainActor func perform() async throws -> some IntentResult {
    try ShortcutInbox.submit(ShortcutInbox.command(request), unlocked: UIApplication.shared.isProtectedDataAvailable)
    return .result()
  }
}

struct MootShortcuts: AppShortcutsProvider {
  static var appShortcuts: [AppShortcut] {
    AppShortcut(
      intent: TalkToMoot(),
      phrases: ["Talk to \(.applicationName)", "Listen with \(.applicationName)"],
      shortTitle: "Start listening", systemImageName: "mic.fill")
    AppShortcut(
      intent: AskMoot(),
      phrases: ["Ask \(.applicationName)", "Give \(.applicationName) a command"],
      shortTitle: "Ask Moot", systemImageName: "text.bubble")
  }
}
