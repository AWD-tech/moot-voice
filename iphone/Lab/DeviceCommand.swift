import Foundation

enum DeviceApp: String, Codable, CaseIterable, Sendable {
  case clock = "Clock"
  case calendar = "Calendar"
  case reminders = "Reminders"
  case notes = "Notes"
  case calculator = "Calculator"
  case maps = "Maps"
  case safari = "Safari"
  case photos = "Photos"
  case music = "Music"
  var bundle: String {
    switch self {
    case .clock: "com.apple.mobiletimer"
    case .calendar: "com.apple.mobilecal"
    case .reminders: "com.apple.reminders"
    case .notes: "com.apple.mobilenotes"
    case .calculator: "com.apple.calculator"
    case .maps: "com.apple.Maps"
    case .safari: "com.apple.mobilesafari"
    case .photos: "com.apple.mobileslideshow"
    case .music: "com.apple.Music"
    }
  }
}
enum DeviceCommand: Codable, Equatable, Sendable {
  enum Page: String, CaseIterable, Codable, Sendable {
    case stopwatch = "Stopwatch", world = "World Clock", alarms = "Alarms", timers = "Timers"
  }
  case show(DeviceApp)
  case clock(Page)
  case sum(Int, Int)
  case product(Int, Int)
  case quotient(Int, Int)
  var app: DeviceApp {
    switch self {
    case .show(let app): app
    case .clock: .clock
    case .sum, .product, .quotient: .calculator
    }
  }
  var summary: String {
    switch self {
    case .show(let app): "Open \(app.rawValue)"
    case .clock(let page): "Show \(page.rawValue) in Clock"
    case .sum(let a, let b): "Calculate \(a) + \(b) in Calculator"
    case .product(let a, let b): "Calculate \(a) × \(b) in Calculator"
    case .quotient(let a, let b): "Calculate \(a) ÷ \(b) in Calculator"
    }
  }
  static func parse(_ text: String) -> Self? {
    let lower = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!?"))
    if let app = DeviceApp.allCases.first(where: {
      let name = $0.rawValue.lowercased()
      return [
        name, name + " now", "open " + name, "open the " + name, "launch " + name,
        "open " + name + " now", "launch " + name + " now",
      ].contains(lower)
    }) {
      return .show(app)
    }
    for page in Page.allCases {
      let name = page.rawValue.lowercased()
      if [
        "open " + name, "show " + name, "show " + name + " in clock", "open " + name + " in clock",
      ].contains(lower) {
        return .clock(page)
      }
    }
    return calculation(lower)
  }

  // Require the whole utterance to describe one operation. Never extract an
  // arithmetic substring from a compound command or accept a trailing action.
  private static func calculation(_ lower: String) -> Self? {
    guard lower.utf8.count <= 220,
      !lower.unicodeScalars.contains(where: {
        CharacterSet.controlCharacters.contains($0) || $0.properties.isBidiControl
      })
    else { return nil }
    let speech = lower.replacingOccurrences(of: "’", with: "'")
      .replacingOccurrences(
        of: #"^(?:ok(?:ay)?[,]? +)?(?:(?:can|could|would) you +)?(?:please +)?"#,
        with: "", options: .regularExpression
      )
      .replacingOccurrences(
        of: #"^(?:go (?:to|into)|open|launch|use) (?:the )?calculator(?: app)?[,]? and (?:then )?"#,
        with: "", options: .regularExpression
      )
      .replacingOccurrences(
        of: #" in (?:the )?calculator(?: app)?$"#, with: "", options: .regularExpression)
    let pattern =
      #"^(?:(calculate|multiply|divide|add|what is|what's) +)?([a-z -]+?|[1-9][0-9]{0,2}) *(\+|×|\*|x|÷|/| plus | times | multiplied by | divided by | by ) *([a-z -]+|[1-9][0-9]{0,2})$"#
    guard let regex = try? NSRegularExpression(pattern: pattern),
      let match = regex.firstMatch(in: speech, range: NSRange(speech.startIndex..., in: speech))
    else { return nil }
    func part(_ index: Int) -> String {
      guard let range = Range(match.range(at: index), in: speech) else { return "" }
      return String(speech[range]).trimmingCharacters(in: .whitespaces)
    }
    func operand(_ text: String) -> Int? {
      if let n = Int(text), (1...999).contains(n), String(n) == text { return n }
      let formatter = NumberFormatter()
      formatter.locale = Locale(identifier: "en_US")
      formatter.numberStyle = .spellOut
      guard let n = formatter.number(from: text)?.intValue, (1...999).contains(n),
        let written = formatter.string(from: NSNumber(value: n)),
        written.replacingOccurrences(of: "-", with: " ")
          == text.replacingOccurrences(of: "-", with: " ")
      else { return nil }
      return n
    }
    let verb = part(1)
    let op = part(3)
    guard let a = operand(part(2)), let b = operand(part(4)) else { return nil }
    let general = ["", "calculate", "what is", "what's"].contains(verb)
    if (general || verb == "add") && ["+", "plus"].contains(op) { return .sum(a, b) }
    if (general || verb == "multiply")
      && (["*", "×", "x", "times", "multiplied by"].contains(op)
        || (verb == "multiply" && op == "by"))
    {
      return .product(a, b)
    }
    if (general || verb == "divide")
      && (["/", "÷", "divided by"].contains(op) || (verb == "divide" && op == "by")) && a % b == 0
    {
      return .quotient(a, b)
    }
    return nil
  }

  var arithmetic: (expression: String, button: String, result: Int)? {
    let a: Int
    let b: Int
    switch self {
    case .sum(let x, let y), .product(let x, let y), .quotient(let x, let y): (a, b) = (x, y)
    default: return nil
    }
    guard (1...999).contains(a), (1...999).contains(b) else { return nil }
    switch self {
    case .sum: return ("\(a) + \(b)", "Add", a + b)
    case .product: return ("\(a) × \(b)", "Multiply", a * b)
    case .quotient where a % b == 0: return ("\(a) ÷ \(b)", "Divide", a / b)
    default: return nil
    }
  }
  var valid: Bool { Self.parse(summary) == self }
}
