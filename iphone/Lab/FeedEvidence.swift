import Foundation

/// Compare only locally visible, stable content. Counts and playback progress
/// change while stationary. Never return post titles or author names to Moot.
enum FeedEvidence {
  // X collapses the tab strip during a scroll. Recognize a timeline by
  // its two tabs or by multiple distinct visible post headers. Reject
  // composition, conversation and search surfaces before a swipe.
  static func timeline(_ labels: [String]) -> Bool {
    let lines = labels.map { $0.lowercased().trimmingCharacters(in: .whitespacesAndNewlines) }
    guard !lines.contains(where: { ["messages","chats","post","compose","bookmarks","search x","replying to"].contains($0) }) else { return false }
    let top = lines.prefix(10).joined(separator: " ")
    if top.contains("for you") && top.contains("following") { return true }
    let authors = lines.compactMap { line -> String? in
      guard let range = line.range(of: #"@[a-z0-9_]{1,15}(?=\s*[·•.\-]?\s*\d{1,3}[smhd]\b)"#, options: .regularExpression)
      else { return nil }
      return String(line[range])
    }
    return Set(authors).count >= 2
  }

  static func identity(_ labels: [String]) -> Set<String> {
    Set(labels.compactMap { raw in
      let text = raw.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
      guard text.count >= 4, text.rangeOfCharacter(from: .letters) != nil,
        !["like", "dislike", "share", "comments", "more", "subscribe", "subscribed", "search",
          "home", "shorts", "following", "for you", "repost", "reply", "bookmark",
          "notifications", "subscriptions", "create", "double tap to", "play", "pause"]
          .contains(where: { text == $0 || text.hasPrefix($0 + ",") || text.hasPrefix($0 + " button") })
      else { return nil }
      return text.replacingOccurrences(of: #"[\d\s\p{P}]+"#, with: " ", options: .regularExpression)
        .trimmingCharacters(in: .whitespaces)
    }.filter { $0.count >= 4 })
  }
  static func changed(before: Set<String>, after: Set<String>, settled: Set<String>) -> Bool {
    guard !before.isEmpty, !after.isEmpty, !settled.isEmpty else { return false }
    return !after.intersection(settled).subtracting(before).isEmpty &&
      !before.subtracting(after.union(settled)).isEmpty
  }
}
