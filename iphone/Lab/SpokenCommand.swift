import Foundation

enum SpokenCommand {
  // Use the system's language order and regional settings. Only select a
  // recognizer if the caller has checked on-device availability.
  static func locales(preferred: [String], current: String, supported: [String]) -> [String] {
    func tag(_ raw: String) -> String { raw.replacingOccurrences(of: "_", with: "-").lowercased() }
    let languages = preferred.map(tag) + [tag(current)]
    let english = languages.filter { $0 == "en" || $0.hasPrefix("en-") }
    let region = tag(current).split(separator: "-").last.map(String.init) ?? ""
    let order = english + ["en-" + region, "en-us", "en-gb"] + languages
    let candidates = supported.sorted()
    var result = [String]()
    for preference in order {
      if let hit = candidates.first(where: {tag($0) == preference}), !result.contains(hit) {
        result.append(hit)
      }
    }
    return result
  }

  // Only resolve a whole, narrowly recognized navigation phrase. Never
  // substitute an alternative into a name, URL, message, draft or approval.
  static func best(_ primary: String, alternatives: [String]) -> String {
    if DeviceCommand.parse(primary) != nil { return primary }
    func normalized(_ phrase: String) -> String {
      phrase.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!"))
        .replacingOccurrences(of: "you tube", with: "youtube")
        .replacingOccurrences(of: "insta gram", with: "instagram")
        .replacingOccurrences(of: "git hub", with: "github")
        .replacingOccurrences(of: "scroll ex", with: "scroll x")
        .replacingOccurrences(of: "scroll axe", with: "scroll x")
        .replacingOccurrences(of: "youtube short", with: "youtube shorts")
        .replacingOccurrences(of: "shortss", with: "shorts")
    }
    let key = normalized(primary)
    guard key.hasPrefix("scroll ") || key.hasPrefix("doomscroll ") || key.hasPrefix("open ") else { return primary }
    for choice in Array(alternatives.prefix(4)) + [key] where normalized(choice) == key {
      guard let command = DeviceCommand.parse(choice), command.directNavigation else { continue }
      return choice
    }
    return primary
  }
}
