import Foundation

struct SpecificPost: Codable, Equatable, Sendable {
  let author: String
  let id: String

  // Parse the original spelling. URL normalization could hide extra path
  // components, escaped separators or a different authority.
  static func parse(_ raw: String) -> SpecificPost? {
    guard raw.utf8.count <= 64, raw.utf8.allSatisfy({ $0 < 128 }) else { return nil }
    let parts = raw.split(separator: "/", omittingEmptySubsequences: false)
    guard parts.count == 6, parts[0] == "https:", parts[1].isEmpty,
      parts[2] == "x.com", parts[4] == "status"
    else { return nil }
    let post = SpecificPost(author: String(parts[3]), id: String(parts[5]))
    return post.valid ? post : nil
  }

  // Decoded commands bypass parse. Revalidate before creating any URL.
  var valid: Bool {
    guard (1...15).contains(author.utf8.count), author.lowercased() != "i",
      author.utf8.allSatisfy({
        (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 95
      }),
      (1...20).contains(id.utf8.count), let number = UInt64(id), number > 0,
      String(number) == id
    else { return false }
    return true
  }

  var url: URL? {
    guard valid else { return nil }
    return URL(string: "https://x.com/\(author)/status/\(id)")
  }
}

/// A single positive command. Do not infer engagement from a topic alone.
enum VideoTopic: String, Codable, Sendable {
  case generation = "AI video generation"
  case ai = "AI"

  static func request(_ text: String) -> Self? {
    let s = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!"))
    let lead = #"^(?:please )?(?:scroll (?:through )?(?:my )?(?:x|twitter)(?: (?:feed|timeline))? and )?like (?:one|a|an|any|the first) "#
    guard let prefix = s.range(of: lead, options: .regularExpression) else { return nil }
    let clause = String(s[prefix.upperBound...])
    let inFeed = prefix.upperBound > s.startIndex && s[prefix].contains("scroll ")
    guard inFeed || clause.hasSuffix(" on my timeline") || clause.hasSuffix(" on x") else { return nil }
    let topic = clause.replacingOccurrences(of: #" on (?:my timeline|x)$"#, with: "", options: .regularExpression)
    if ["ai video","ai generated video","ai-generated video","video about ai"].contains(topic) { return .ai }
    if topic.range(of: #"^video (?:about|on|that has to do with|related to) (?:ai video generation|generating videos with ai|ai-generated video|ai video generators)$"#, options: .regularExpression) != nil { return .generation }
    return nil
  }

  func matches(caption: String, video: Bool) -> Bool {
    guard video else { return false }
    let s = caption.lowercased().replacingOccurrences(of: #"[\s_-]+"#, with: " ", options: .regularExpression)
    guard s.range(of: #"\b(?:ad|promoted|sponsored|not ai|no ai|non ai|anti ai|giveaway|nsfw)\b"#, options: .regularExpression) == nil else { return false }
    if self == .ai && s.range(of: #"\b(?:ai|artificial intelligence)\b"#, options: .regularExpression) != nil { return true }
    return s.range(of: #"\b(?:ai video (?:generation|generators?|models?|tools?)|ai generated (?:video|film|clip)s?|(?:text|image) to video|generated (?:this )?(?:video|clip) (?:using|with) ai|aivideo(?:generation)?)\b"#, options: .regularExpression) != nil
  }
}
