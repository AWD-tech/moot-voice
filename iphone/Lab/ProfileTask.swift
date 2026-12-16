import Foundation

/// A request names one profile and a fixed prefix of its grid.
struct ProfileTask: Equatable, Codable, Sendable {
  let handle: String
  let count: Int

  var valid: Bool {
    (0...10).contains(count) && handle.range(of: #"^[a-z0-9_]{1,30}$"#, options: .regularExpression) != nil
      && !["accounts","explore","reels","stories","settings","oauth","direct","p"].contains(handle)
  }
  static func parse(_ text: String) -> ProfileTask? {
    let s = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!"))
    let pattern = #"^(?:please )?(?:find|open|show) @?([a-z0-9_]{1,30})(?:['’]s instagram| on instagram)(?: and (?:scroll (?:through (?:the )?posts )?and )?like (?:the )?first ([1-9]|10) posts)?$"#
    guard let re = try? NSRegularExpression(pattern: pattern), let m = re.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)),
          let handle = Range(m.range(at: 1), in: s) else { return nil }
    let count = Range(m.range(at: 2), in: s).flatMap { Int(s[$0]) } ?? 0
    let task = ProfileTask(handle: String(s[handle]), count: count)
    return task.valid ? task : nil
  }
  var link: URL? { valid ? URL(string: "https://www.instagram.com/" + handle + "/") : nil }
}
