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
  var app: DeviceApp {
    switch self {
    case .show(let app): app
    case .clock: .clock
    case .sum: .calculator
    }
  }
  var summary: String {
    switch self {
    case .show(let app): "Open \(app.rawValue)"
    case .clock(let page): "Show \(page.rawValue) in Clock"
    case .sum(let a, let b): "Calculate \(a) + \(b) in Calculator"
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
    guard lower.hasPrefix("calculate ") else { return nil }
    let expression = String(lower.dropFirst(10)).replacingOccurrences(of: " plus ", with: "+")
      .replacingOccurrences(of: " in calculator", with: "")
    let sides = expression.components(separatedBy: "+").map {
      $0.trimmingCharacters(in: .whitespaces)
    }
    guard sides.count == 2, let a = Int(sides[0]), let b = Int(sides[1]),
      String(a) == sides[0], String(b) == sides[1], (1...999).contains(a), (1...999).contains(b)
    else { return nil }
    return .sum(a, b)
  }
  var valid: Bool { Self.parse(summary) == self }
}
