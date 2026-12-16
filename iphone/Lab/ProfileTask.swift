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
    let counts = ["one","two","three","four","five","six","seven","eight","nine","ten"]
    let pattern = #"^(?:please )?(?:find|open|show) @?([a-z0-9_]{1,30})(?:['’]s instagram| on instagram)(?: and (?:scroll (?:through (?:the )?posts )?and )?like (?:the )?first ([1-9]|10|\#(counts.joined(separator: "|"))) posts)?$"#
    guard let re = try? NSRegularExpression(pattern: pattern), let m = re.firstMatch(in: s, range: NSRange(s.startIndex..., in: s)),
          let handle = Range(m.range(at: 1), in: s) else { return nil }
    var count = 0
    if let range = Range(m.range(at: 2), in: s) {
      let token = String(s[range])
      guard let value = Int(token) ?? counts.firstIndex(of: token).map({ $0 + 1 }) else { return nil }
      count = value
    }
    let task = ProfileTask(handle: String(s[handle]), count: count)
    return task.valid ? task : nil
  }
  var link: URL? { valid ? URL(string: "https://www.instagram.com/" + handle + "/") : nil }
}

extension ProfileTask {
  /// Match the actual handle and a distinct verification label, never a substring of a name.
  func matchesHeader(_ name: String, adjacentBadge: Bool) -> Bool {
    let text = name.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
    return [handle, "@"+handle].contains { base in
      (adjacentBadge && text == base) || text == base+", verified" || text == base+" verified"
    }
  }
}

/// A continuation may only extend the verified prefix. Already-liked posts advance
/// the cursor without increasing the number of new likes.
struct ProfileProgress: Equatable {
  let checked: Int
  let liked: Int
  static let start = Self(checked: 0, liked: 0)

  func advancing(checked next: Int, liked new: Int, limit: Int) -> Self? {
    guard (1...10).contains(limit), next > checked, next <= limit, new >= liked,
          new <= next, new - liked <= next - checked else { return nil }
    return Self(checked: next, liked: new)
  }

  /// Require a contiguous overlap. A missing row, reordered tile or repeated
  /// label makes "the first N posts" ambiguous.
  static func offset(known: [String], page: [String]) -> Int? {
    guard let first = page.first, let index = known.firstIndex(of: first),
          Set(known).count == known.count, Set(page).count == page.count else { return nil }
    let overlap = known.count - index
    guard page.count > overlap, page.prefix(overlap).elementsEqual(known.suffix(overlap)),
          Set(known).isDisjoint(with: page.dropFirst(overlap)) else { return nil }
    return index
  }
}
