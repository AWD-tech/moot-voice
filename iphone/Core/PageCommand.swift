import Foundation

enum PageCommand: Equatable {
  case tap(String)
  case scroll(Int)
  case back, forward, list, stop, title
  static func parse(_ raw: String) -> Self? {
    guard PhoneCommand.safe(raw) else { return nil }
    let text = ShortcutBinding.normalize(raw)
    switch text {
    case "scroll down", "page down", "down": return .scroll(1)
    case "scroll up", "page up", "up": return .scroll(-1)
    case "back", "go back": return .back
    case "forward", "go forward": return .forward
    case "what can i tap", "list links", "show links", "list controls", "show controls":
      return .list
    case "what page is this", "where am i", "read title": return .title
    case "stop", "cancel", "never mind": return .stop
    default: break
    }
    for prefix in ["tap ", "click ", "press ", "select "] where text.hasPrefix(prefix) {
      let label = String(text.dropFirst(prefix.count)).trimmingCharacters(in: .whitespaces)
      guard !label.isEmpty, label.count <= 90 else { return nil }
      return .tap(label)
    }
    return nil
  }

  static func allows(_ target: URL, from initial: URL) -> Bool {
    guard target.scheme?.lowercased() == "https", let h = target.host?.lowercased(),
      target.user == nil, target.password == nil, target.port == nil || target.port == 443,
      let first = initial.host?.lowercased(), PhoneCommand.validHost(first),
      PhoneCommand.validHost(h)
    else { return false }
    if ["www.wikipedia.org", "en.wikipedia.org", "wikipedia.org"].contains(first) {
      return h == "wikipedia.org" || h.hasSuffix(".wikipedia.org")
    }
    return h == first || h == "www." + first
  }
}

enum NativeGuide {
  static func instructions(_ input: String) -> String? {
    guard PhoneCommand.safe(input), input.count <= 110 else { return nil }
    let lower = ShortcutBinding.normalize(input)
    if [
      "show stopwatch", "show the stopwatch", "open stopwatch", "show world clock", "show alarms",
      "show timers",
    ].contains(lower) {
      let tab = lower.replacingOccurrences(of: "show ", with: "").replacingOccurrences(
        of: "open ", with: ""
      ).replacingOccurrences(of: "the ", with: "").capitalized
      return "With Apple Voice Control on, say “Open Clock”, then “Tap \(tab)”."
    }
    if ["voice control", "control my phone", "how do i control my phone", "how do i click"]
      .contains(lower)
    {
      return
        "Turn on Voice Control in Settings → Accessibility. Say “Show numbers”, then “Tap” and the number you see."
    }
    if lower.hasPrefix("tap ") || lower.hasPrefix("click ") {
      return
        "In the target app, use Apple Voice Control. Say “Show names”, then “Tap” and the visible name."
    }
    if lower.hasPrefix("open ") || lower.hasPrefix("launch ") {
      return
        "With Apple Voice Control on, say “Open” and the app name. Say “Show numbers” to choose a control."
    }
    return nil
  }
}
