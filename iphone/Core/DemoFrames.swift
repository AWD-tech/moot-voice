import Foundation

/// Only fixed screen labels survive a frame. Coordinates use Vision's bottom-left origin.
struct DemoFrames {
  enum Hint: Equatable { case app(String), page(String) }
  struct Label {
    let text: String
    let y: CGFloat
  }
  private var previous: Hint?
  private(set) var steps: [Hint] = []
  private(set) var overflow = false

  mutating func append(_ labels: [Label]) {
    let candidate = Self.screen(labels)
    defer { previous = candidate }
    guard let candidate, previous == candidate, steps.last != candidate else { return }
    guard steps.count < 16 else { overflow = true; return }
    steps.append(candidate)
  }

  private static func screen(_ labels: [Label]) -> Hint? {
    let cleaned = labels.map {
      Label(text: $0.text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(), y: $0.y)
    }
    let top = Set(cleaned.filter { $0.y > 0.70 }.map(\.text))
    let bottom = Set(cleaned.filter { $0.y < 0.16 }.map(\.text))
    let all = Set(cleaned.map(\.text))
    var candidates: [Hint] = []
    let clock = ["World Clock", "Alarms", "Stopwatch", "Timers"]
    if clock.filter({ bottom.contains($0.lowercased()) }).count >= 3 {
      var pages = clock.filter { top.contains($0.lowercased()) }
      if all.isSuperset(of: ["lap", "start"]), !pages.contains("Stopwatch") {
        pages.append("Stopwatch")
      }
      guard pages.count == 1 else { return nil }
      candidates.append(.page(pages[0]))
    }
    if top.contains("messages"), !top.isDisjoint(with: ["filters", "edit", "search"]) {
      candidates.append(.app("Messages"))
    }
    if top.contains("notes"), !top.isDisjoint(with: ["folders", "search"]) {
      candidates.append(.app("Notes"))
    }
    if top.contains("photos"), bottom.isSuperset(of: ["library", "collections"]) {
      candidates.append(.app("Photos"))
    }
    if top.contains("youtube"), bottom.isSuperset(of: ["shorts", "subscriptions"]) {
      candidates.append(.app("YouTube"))
    }
    if all.contains("ac"), bottom.contains("="), all.contains("÷"),
      all.intersection(Set((0...9).map(String.init))).count >= 7 {
      candidates.append(.app("Calculator"))
    }
    return candidates.count == 1 ? candidates.first : nil
  }
}
