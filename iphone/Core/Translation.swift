import Foundation

/// Only retain the user's own source after a matching, nonempty callback.
/// A returned translation is display text. It never becomes another command.
struct RecentTranslation {
  let source: String
  let returned: Date

  func text(at now: Date) -> String? {
    (0..<90).contains(now.timeIntervalSince(returned)) ? source : nil
  }
}

struct TranslationRequest: Equatable {
  let binding: ShortcutBinding
  let source: String

  var language: String { binding.translationLanguage ?? "" }
  var action: PhoneAction { .shortcut(name: binding.name, input: source) }
  var valid: Bool {
    !language.isEmpty && ShortcutBinding.validLanguage(language) && action.valid
      && Snapshot.canReadAloud(source) && Snapshot.canReadAloud(binding.name)
  }
  var detail: String {
    """
    Translate into \(language) with “\(binding.name)”?

    \(source)

    Only this text goes to your shortcut. Check its actions first. It may share data.
    """
  }

  enum Match: Equatable {
    case review(TranslationRequest)
    case clarify(String)
  }
  static func parse(
    _ command: String, bindings: [ShortcutBinding], previous: String? = nil
  ) -> Match? {
    guard command.utf8.count <= 2048 else { return nil }
    let trimmed = command.replacingOccurrences(
      of: #"(?i)^(?:(?:hey +)?moot[, ]+)?(?:(?:can|could|would) +you +)?(?:please +)?"#,
      with: "", options: .regularExpression)
    let followUp =
      #"(?i)^(?:now +in|actually,? +in|(?:(?:now +)?do|say) +(?:it|that) +in|(?:change|switch) +(?:the +)?(?:target +)?language +to|translate +(?:it|that) +(?:to|into)) +"#
    let direct = #"(?i)^(?:translate|how +do +you +say) +"#
    let target: String
    let input: String
    if let start = trimmed.range(of: followUp, options: .regularExpression) {
      guard let previous else { return .clarify("What text should I translate?") }
      target = String(trimmed[start.upperBound...])
      input = previous
    } else if let start = trimmed.range(of: direct, options: .regularExpression) {
      let remainder = String(trimmed[start.upperBound...])
      // Split at the last preposition to preserve phrases like “see you in Paris”.
      let separator =
        trimmed.lowercased().hasPrefix("translate ") ? #"(?i) +(?:to|into) +"# : #"(?i) +in +"#
      guard let separator = try? Regex(separator), let split = remainder.ranges(of: separator).last
      else {
        return .clarify("Say “Translate hello into Japanese”.")
      }
      input = String(remainder[..<split.lowerBound])
      target = String(remainder[split.upperBound...])
    } else {
      return nil
    }
    let name = target.replacingOccurrences(
      of: #"(?i)(?:,? +(?:instead|please))?[.!?]*$"#, with: "", options: .regularExpression)
    guard PhoneCommand.safe(command), ShortcutBinding.validLanguage(name) else {
      return .clarify("Choose one target language.")
    }
    let destinations = bindings.filter { $0.translationLanguage?.lowercased() == name.lowercased() }
    guard destinations.count == 1, let binding = destinations.first else {
      return .clarify("Link a shortcut for \(name) in Phone → Add voice command → Translation.")
    }
    let request = Self(binding: binding, source: input)
    guard request.valid else {
      return .clarify("Use a short phrase without passwords, private codes or line breaks.")
    }
    return .review(request)
  }
}
