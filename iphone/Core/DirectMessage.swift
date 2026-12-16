import Foundation

/// Only a direct user request can create this transient review. No contact,
/// recipient or message is serializable by Moot's saved work or routines.
struct DirectMessage: Equatable {
  struct Contact: Equatable {
    let given: String
    let middle: String
    let family: String
    let phones: [String]
    var name: String { [given, middle, family].filter { !$0.isEmpty }.joined(separator: " ") }
  }
  enum Request: Equatable {
    case invalid
    case draft(name: String, body: String, sendRequested: Bool = false)
  }
  let name: String
  let number: String
  let body: String
  let limited: Bool
  let sendRequested: Bool

  var detail: String {
    let scope = limited ? "Matched only among contacts you allowed." : "Matched in Contacts."
    return "\(scope)\n\nTo\n\(name)\n\(number)\n\nMessage\n\(body)\n\nCheck the number. You press Send in Messages."
  }

  /// Reserve malformed direct requests too. Never pass them to a chat provider or shortcut.
  static func parse(_ text: String) -> Request? {
    let prefix = #"(?i)^(?:(?:okay|ok|hey moot),?\s+)?(?:(?:can|could|would|will) you\s+)?(?:please\s+)?"#
    let plain = text.replacingOccurrences(of: prefix, with: "", options: .regularExpression)
    let command: Range<String.Index>
    let delimiter: String
    if let match = plain.range(of: #"(?i)^open\s+(?:imessage|messages)\s*[,.:]?\s+(?:and\s+)?(?:respond|reply)\s+to\b"#, options: .regularExpression) {
      command = match
      delimiter = " with "
    } else if let match = plain.range(of: #"(?i)^(?:message|text)\b"#, options: .regularExpression) {
      command = match
      delimiter = " saying "
    } else { return nil }
    let rest = String(plain[command.upperBound...]).trimmingCharacters(in: .whitespaces)
    guard PhoneCommand.safe(text), let separator = rest.range(of: delimiter, options: .caseInsensitive)
    else { return .invalid }
    let name = String(rest[..<separator.lowerBound]).trimmingCharacters(in: .whitespaces)
    var body = String(rest[separator.upperBound...]).trimmingCharacters(in: .whitespaces)
    let suffix = body.range(of: #"(?i),?\s+and\s+send[.!]?$"#, options: .regularExpression)
    if let suffix { body.removeSubrange(suffix) }
    guard validName(name), ReplyDraft.valid(body) else { return .invalid }
    return .draft(name: name, body: body, sendRequested: suffix != nil)
  }

  private static func validName(_ name: String) -> Bool {
    name.count <= 90 && PhoneCommand.safe(name)
      && name.range(of: #"^[\p{L}\p{M}]+(?:[ ’'-][\p{L}\p{M}]+)*$"#, options: .regularExpression) != nil
  }

  static func matches(_ contact: Contact, name: String) -> Bool {
    [contact.given, contact.name].contains { $0.lowercased() == name.lowercased() }
  }

  static func resolve(_ request: Request, contacts: [Contact], limited: Bool) -> Self? {
    guard case .draft(let name, let body, let sendRequested) = request, validName(name), ReplyDraft.valid(body) else { return nil }
    let found = contacts.filter { matches($0, name: name) }
    guard found.count == 1, let person = found.first, validName(person.name),
      person.phones.count == 1, let raw = person.phones.first, PhoneCommand.safe(raw),
      raw.range(of: #"^\+?[0-9 ()-]+$"#, options: .regularExpression) != nil
    else { return nil }
    let number = raw.filter { $0 == "+" || $0.isNumber }
    guard (7...15).contains(number.filter(\.isNumber).count) else { return nil }
    return Self(name: person.name, number: number, body: body, limited: limited, sendRequested: sendRequested)
  }
}
