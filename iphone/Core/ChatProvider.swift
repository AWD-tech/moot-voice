import Foundation

/// An installed app's Shortcuts action uses the account signed in to that app.
/// The name is user-controlled. A preset is never proof an action is installed.
enum ChatProvider: String, CaseIterable, Identifiable {
  case off = "Commands only"
  case chatGPT = "ChatGPT"
  case gemini = "Gemini"
  case claude = "Claude"
  case grok = "Grok"
  case other = "Other shortcut"
  case apple = "Apple on device"
  var id: String { rawValue }
  var external: Bool { self != .off && self != .apple }
  var suggestedName: String { self == .other ? "" : "Ask " + rawValue }
}

struct ChatRequest: Equatable {
  let provider: ChatProvider
  let name: String
  let text: String
  var planning = false
  var action: PhoneAction { .shortcut(name: name, input: text) }
  var valid: Bool { provider.external && action.valid && Snapshot.canReadAloud(text) }
  var detail: String {
    "Run “\(name)” in Shortcuts with only this text? Check that the shortcut uses your intended account.\n\n\(text)"
  }
}

/// Only reviewed chat or translation tickets accept display text from Shortcuts.
struct TextExchange {
  private var pending: ShortcutTicket?
  var waiting: Bool { pending != nil }
  mutating func cancel() { pending = nil }
  mutating func begin(_ question: ChatRequest, now: Date = Date()) -> URL? {
    begin(question.valid ? question.action : nil, now: now)
  }
  mutating func begin(_ translation: TranslationRequest, now: Date = Date()) -> URL? {
    begin(translation.valid ? translation.action : nil, now: now)
  }
  private mutating func begin(_ action: PhoneAction?, now: Date) -> URL? {
    pending = nil
    let ticket = ShortcutTicket(scheme: "moot-mobile", now: now)
    guard let action, let url = ticket.launchURL(for: action) else { return nil }
    pending = ticket
    return url
  }
  enum Outcome: Equatable {
    case answer(String)
    case cancelled, failed, empty, expired
    var text: String {
      switch self {
      case .answer(let value): value
      case .cancelled: "Shortcut cancelled."
      case .failed: "Check the shortcut name and its actions."
      case .empty: "No text returned. Make the answer the last output of your shortcut."
      case .expired: "The shortcut request expired. Ask again."
      }
    }
  }
  mutating func receive(_ url: URL, now: Date = Date()) -> Outcome? {
    guard let item = pending else { return nil }
    guard (0..<120).contains(now.timeIntervalSince(item.issued)) else {
      cancel()
      return .expired
    }
    guard url.absoluteString.utf8.count <= 65536,
      let status = ShortcutTicket.takeStatus(&pending, url: url, now: now)
    else { return nil }
    switch status {
    case .error: return .failed
    case .cancel: return .cancelled
    case .success:
      let values =
        URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?
        .filter { $0.name == "result" } ?? []
      guard values.count == 1,
        let result = values.first?.value?.trimmingCharacters(in: .whitespacesAndNewlines),
        !result.isEmpty,
        !result.unicodeScalars.contains(where: {
          $0.properties.isBidiControl
            || (CharacterSet.controlCharacters.contains($0)
              && !CharacterSet.whitespacesAndNewlines.contains($0))
        })
      else { return .empty }
      return .answer(result.count > 4000 ? String(result.prefix(4000)) + "…" : result)
    }
  }
}
