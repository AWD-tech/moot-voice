import Foundation

/// Creates a local shortcut request, never a delivery receipt. No callback or retry.
enum MessageHandoff {
  static let name = "Moot Send Message"
  static func decision(_ text: String) -> Bool? {
    var words = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    if words.last == "." || words.last == "!" { words.removeLast() }
    switch words {
    case "send now": return true
    case "cancel", "stop", "never mind", "nevermind": return false
    default: return nil
    }
  }
  static func url(_ message: DirectMessage) -> URL? {
    guard message.sendRequested,
          message.number.range(of: #"^\+?[0-9]{7,15}$"#, options: .regularExpression) != nil,
          ReplyDraft.valid(message.body),
          let json = try? JSONEncoder().encode(["recipient": message.number, "message": message.body]),
          let input = String(data: json, encoding: .utf8) else { return nil }
    var parts = URLComponents()
    parts.scheme = "shortcuts"
    parts.host = "run-shortcut"
    parts.queryItems = [
      URLQueryItem(name: "name", value: name), URLQueryItem(name: "input", value: "text"),
      URLQueryItem(name: "text", value: input)
    ]
    parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
    return parts.url
  }
}

extension External {
  var isMessageSend: Bool {
    if case .sendViaShortcut = self { return true }
    return false
  }

  var messageReadback: String? {
    switch self {
    case .addressed(let m), .sendViaShortcut(let m):
      let ending = m.number.suffix(3).map(String.init).joined(separator: " ")
      let prompt = isMessageSend ? "Send through your shortcut?" : "Open this draft in Messages?"
      let instruction = isMessageSend ? "Say send now, or cancel, after I finish." : "Say run once, or cancel, after I finish."
      return "To \(m.name), number ending \(ending). Message. \(m.body). \(prompt) \(instruction)"
    default: return nil
    }
  }
}
