import Foundation

/// Only fixed screen labels survive a frame. Coordinates use Vision's bottom-left origin.
struct DemoFrames {
  enum Hint: Equatable { case app(String), page(String), instagramScroll, swipe(up: Bool) }
  private var lastPositions = [Int: CGFloat]()
  private var moving = false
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
    if candidate == previous {
      var current = [Int: CGFloat]()
      for label in labels where label.y > 0.08 && label.y < 0.84 && label.text.count >= 4 {
        current[label.text.lowercased().hashValue] = label.y
      }
      let shifts = current.compactMap { key, y in lastPositions[key].map { y - $0 } }
      let up = shifts.contains { d in d > 0.09 && shifts.filter { abs($0-d) < 0.025 }.count >= 2 }
      let down = shifts.contains { d in d < -0.09 && shifts.filter { abs($0-d) < 0.025 }.count >= 2 }
      defer { lastPositions = current; moving = up || down }
      if up != down, !moving {
        guard steps.count < 16 else { overflow = true; return }
        steps.append(up && candidate == .app("Instagram") ? .instagramScroll : .swipe(up: up))
        return
      }
      if case .swipe = steps.last { return }
      if steps.last == .instagramScroll && previous == candidate { return }
    } else {
      lastPositions = [:]
      moving = false
    }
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
    if top.contains("instagram") || (top.contains("posts") && all.contains("follow") &&
       (all.contains("view insights") || all.contains(where: { $0.hasPrefix("liked by ") }))) {
      candidates.append(.app("Instagram"))
    }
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
