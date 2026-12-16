import Foundation

/// Ambient transcripts cannot approve a review or continue an earlier command.
enum WakePhrase {
  static func command(_ text: String) -> String? {
    let phrase = text.trimmingCharacters(in: .whitespacesAndNewlines)
    let check = ShortcutBinding.normalize(phrase)
    if ["stop", "stop listening", "stop moot", "cancel"].contains(check) { return "stop" }
    guard let prefix = phrase.range(of: #"(?i)^hey[ ,]+moot[,.! ]+"#, options: .regularExpression) else { return nil }
    let body = String(phrase[prefix.upperBound...]).trimmingCharacters(in: .whitespaces)
    switch ShortcutBinding.normalize(body) {
    case "", "run once", "send now", "confirm", "confirm action", "yes", "approve": return nil
    case "stop", "stop listening", "cancel": return "stop"
    default: return body
    }
  }
}
