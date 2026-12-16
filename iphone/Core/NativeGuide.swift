import Foundation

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
