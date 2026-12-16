import Foundation

enum PhoneAction: Equatable {
  case reminder(String)
  case shortcut(name: String, input: String?)

  var title: String {
    switch self {
    case .reminder: return "Add a reminder?"
    case .shortcut: return "Run this shortcut?"
    }
  }

  var detail: String {
    switch self {
    case .reminder(let text):
      return "“\(text)”\n\nAdd to the default Reminders list without a date or alert."
    case .shortcut(let name, let input):
      let value = input.map { "Send this text to Shortcuts\n“\($0)”" } ?? "No input text."
      return "“\(name)”\n\n\(value)\n\nOnly run a shortcut you trust. It may change data or share information."
    }
  }

  static func parse(_ text: String) -> Self? {
    let line = text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard line.utf8.count <= 2048 else { return nil }
    let reminder = #"(?i)^(?:please +)?(?:remind +me +to +|(?:(?:add|create|set) +(?:a +)?(?:new +)?|new +)reminder(?: +to +| *: *| +)|reminder *: *)"#
    if let prefix = line.range(of: reminder, options: .regularExpression) {
      let action = Self.reminder(String(line[prefix.upperBound...]).trimmingCharacters(in: .whitespaces))
      return action.valid ? action : nil
    }
    let shortcut = #"(?i)^(?:please +)?run +(?:my +)?shortcut(?: *: *| +)"#
    guard let prefix = line.range(of: shortcut, options: .regularExpression) else { return nil }
    let rest = String(line[prefix.upperBound...]).trimmingCharacters(in: .whitespaces)
    guard rest.range(of: #"(?i)^with +input\b"#, options: .regularExpression) == nil else { return nil }
    let separator = rest.range(of: #"(?i) +with +input\b *:? *"#, options: .regularExpression)
    let name = String(rest[..<(separator?.lowerBound ?? rest.endIndex)])
    let input = separator.map { String(rest[$0.upperBound...]) }
    let action = Self.shortcut(name: name, input: input)
    return action.valid ? action : nil
  }

  var valid: Bool {
    func plain(_ text: String, max: Int) -> Bool {
      !text.isEmpty && text.count <= max && text.utf8.count <= 1500 &&
        text == text.trimmingCharacters(in: .whitespacesAndNewlines) &&
        !text.unicodeScalars.contains {
          CharacterSet.controlCharacters.contains($0) || CharacterSet.newlines.contains($0) ||
            $0.properties.isBidiControl
        }
    }
    switch self {
    case .shortcut(let name, let input):
      return plain(name, max: 120) && (input.map { plain($0, max: 500) } ?? true)
    case .reminder(let text):
      guard plain(text, max: 240), text.lowercased() != "to" else { return false }
      // Don't silently turn a time, location or recurrence request into plain text.
      let schedule = #"(?i)\b(?:today|tomorrow|tonight|yesterday|later|soon|next|every|repeat|recurring|daily|weekly|monthly|yearly|weekends?|weekdays?|morning|afternoon|evening|night|noon|midnight|when|before|after|until|by|at|o['’]clock|mon(?:days?)?|tue(?:sdays?)?|wed(?:nesdays?)?|thu(?:rsdays?)?|fri(?:days?)?|sat(?:urdays?)?|sun(?:days?)?|seconds?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\b|\b\d{1,2}(?::\d{2}| *(?:am|pm)\b|[/-]\d{1,2})"#
      guard text.range(of: schedule, options: .regularExpression) == nil,
        let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.date.rawValue)
      else { return false }
      return detector.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) == nil
    }
  }
}

/// A callback can report one status for one launch. Its output is never an instruction.
struct ShortcutTicket {
  let nonce = UUID()
  let issued: Date
  let scheme: String

  init(scheme: String, now: Date = Date()) {
    self.scheme = scheme
    issued = now
  }

  func launchURL(for action: PhoneAction) -> URL? {
    guard case .shortcut(let name, let input) = action, action.valid,
      ["moot-mobile", "moot-developer"].contains(scheme) else { return nil }
    var parts = URLComponents()
    parts.scheme = "shortcuts"
    parts.host = "x-callback-url"
    parts.path = "/run-shortcut"
    var items = [URLQueryItem(name: "name", value: name)]
    if let input {
      items.append(URLQueryItem(name: "input", value: "text"))
      items.append(URLQueryItem(name: "text", value: input))
    }
    for result in ["success", "cancel", "error"] {
      let callback = "\(scheme)://shortcut-result/\(nonce.uuidString)/\(result)"
      items.append(URLQueryItem(name: "x-" + result, value: callback))
    }
    parts.queryItems = items
    parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
    return parts.url
  }

  enum Status { case success, cancel, error }
  static func consume(_ ticket: inout Self?, url: URL, now: Date = Date()) -> String? {
    switch takeStatus(&ticket, url: url, now: now) {
    case .success: return "Shortcuts reported success. Check the result in the app."
    case .cancel: return "Shortcuts reported cancellation."
    case .error: return "Shortcuts reported an error. Check the shortcut."
    case nil: return nil
    }
  }

  static func takeStatus(_ ticket: inout Self?, url: URL, now: Date) -> Status? {
    guard let item = ticket else { return nil }
    guard (0..<120).contains(now.timeIntervalSince(item.issued)) else {
      ticket = nil
      return nil
    }
    guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
      parts.scheme == item.scheme, parts.host == "shortcut-result", parts.port == nil,
      parts.user == nil, parts.password == nil, parts.fragment == nil else { return nil }
    let base = "/" + item.nonce.uuidString + "/"
    let status: Status
    switch parts.percentEncodedPath {
    case base + "success": status = .success
    case base + "cancel": status = .cancel
    case base + "error": status = .error
    default: return nil
    }
    ticket = nil
    return status
  }
}
