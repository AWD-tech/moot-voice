import Foundation

/// Typed commands choose a fixed app and a bounded operation.
/// No arbitrary bundle ID, URL, script or free-form coordinate enters the driver.
enum LabAction: Equatable, Codable, Sendable {
  case read, check, uncheck, open, scroll
  case insert(String)
  case device(DeviceCommand)
  var appName: String {
    if case .device(let action) = self { return action.app.rawValue }
    return "Moot Pad"
  }
  var label: String {
    switch self {
    case .device(let operation): operation.summary
    case .read: "Read the sample heading"
    case .check: "Check Reviewed"
    case .uncheck: "Uncheck Reviewed"
    case .open: "Open details"
    case .scroll: "Scroll to the last line"
    case .insert(let value): "Type “\(value)” in the blank field"
    }
  }
  static func parse(_ text: String) -> Self? {
    if let device = DeviceCommand.parse(text) { return .device(device) }
    switch text.lowercased() {
    case "read", "read heading": return .read
    case "check", "check reviewed": return .check
    case "uncheck", "uncheck reviewed": return .uncheck
    case "details", "open details": return .open
    case "scroll", "scroll down": return .scroll
    default:
      guard text.lowercased().hasPrefix("type ") else { return nil }
      let value = String(text.dropFirst(5))
      guard
        value.range(of: #"^[a-zA-Z][a-zA-Z ,.'!?-]{0,47}$"#, options: .regularExpression) != nil,
        value.allSatisfy({ !$0.isNewline }), !value.hasSuffix(" ")
      else { return nil }
      return .insert(value)
    }
  }
}

struct LabTicket: Codable, Equatable {
  let session: UUID
  let nonce: UUID
  let action: LabAction
  let created: Date
  func valid(for owner: UUID, now: Date) -> Bool {
    session == owner && (0..<60).contains(now.timeIntervalSince(created))
      && {
        if case .device(let op) = action { return op.valid }
        if case .insert(let text) = action { return LabAction.parse("type " + text) == action }
        return true
      }()
  }
  var encoded: String {
    (try? JSONEncoder().encode(self).base64EncodedString()) ?? ""
  }
  static func decode(_ string: String, session: UUID, now: Date = Date()) -> Self? {
    guard string.utf8.count < 1024, let data = Data(base64Encoded: string),
      let ticket = try? JSONDecoder().decode(Self.self, from: data),
      ticket.valid(for: session, now: now)
    else { return nil }
    return ticket
  }
}

struct LabSession: Equatable {
  let id: UUID
  private(set) var proposed: LabTicket?
  private(set) var pending: LabTicket?
  private(set) var report = ""
  mutating func propose(_ action: LabAction, now: Date = Date()) {
    guard pending == nil else { return }
    proposed = LabTicket(session: id, nonce: UUID(), action: action, created: now)
    report = ""
  }
  mutating func confirm(_ nonce: UUID, now: Date = Date()) {
    guard let offer = proposed, offer.nonce == nonce, pending == nil else { return }
    proposed = nil
    guard offer.valid(for: id, now: now) else {
      report = "Review expired."
      return
    }
    pending = offer
    report = "Waiting for the test runner."
  }
  mutating func receive(_ receipt: String, now: Date = Date()) {
    guard let action = pending, action.valid(for: id, now: now) else {
      expire(now)
      return
    }
    let key = action.nonce.uuidString
    if receipt == key + "-ok" {
      report =
        action.action == .read
        ? "Verified heading · Field notes" : "Verified in \(action.action.appName)."
    } else if receipt == key + "-stop" {
      report = "Unverified. Check the target app before trying again."
    } else {
      return
    }
    pending = nil
  }
  mutating func expire(_ now: Date) {
    if let ticket = pending ?? proposed, !ticket.valid(for: id, now: now) { cancel() }
  }
  mutating func cancel() {
    report = pending == nil ? "Cancelled." : "Waiting stopped. Check the target app for any change."
    proposed = nil
    pending = nil
  }
}
