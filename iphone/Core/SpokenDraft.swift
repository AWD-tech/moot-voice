import Foundation

/// One explicitly armed utterance. Once the app leaves the foreground the result
/// can only become a draft, even if recognition finishes after the user returns.
struct SpokenDraft {
  private var start: Date?
  private var text: String?
  private(set) var left = false
  var armed: Bool { start != nil }
  mutating func startCapture(now: Date = Date()) {
    self = Self()
    start = now
  }
  mutating func leave(recording: Bool, now: Date = Date()) -> Bool {
    guard recording, let start, (0..<45).contains(now.timeIntervalSince(start)) else {
      self = Self()
      return false
    }
    left = true
    return true
  }
  mutating func finish(_ value: String, now: Date = Date()) {
    guard let start, (0..<45).contains(now.timeIntervalSince(start)), value.count <= 2000,
      !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
      Request.parse(value) != .stop
    else {
      self = Self()
      return
    }
    text = value
  }
  mutating func take(now: Date = Date()) -> String? {
    defer { self = Self() }
    guard let start, (0..<90).contains(now.timeIntervalSince(start)) else { return nil }
    return text
  }
}
