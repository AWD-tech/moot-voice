import Foundation

/// The app supplies its fixed app and Clock enums. No payload can contain
/// a transcript, a task, a location, a screenshot, a message or a shortcut.
enum LearnedBehavior<App: Codable & Equatable, Page: Codable & Equatable>: Codable, Equatable {
  case tasks, newTask, appendNote, reply, calendar
  case show(App)
  case clock(Page)
  case lesson(String)
  case instagramScroll
  case swipe(up: Bool)
}

struct LearnedRoutine<Step: Codable & Equatable>: Codable, Equatable, Identifiable {
  let id: UUID
  let steps: [Step]
}

/// Only saved routines are persisted. Stopping, editing and importing are
/// review operations. None constitutes permission to run a step.
struct WatchLearn<Step: Codable & Equatable> {
  typealias Routine = LearnedRoutine<Step>
  static var maxSteps: Int { 16 }
  static var maxRoutines: Int { 12 }

  private(set) var saved: [Routine]
  private(set) var session: UUID?
  private(set) var draft: [Step] = []
  private(set) var reviewing = false
  private var editing: UUID?

  init(saved: [Routine] = []) {
    var seen = Set<UUID>()
    self.saved = Array(saved.filter {
      (1...Self.maxSteps).contains($0.steps.count) && seen.insert($0.id).inserted
    }.prefix(Self.maxRoutines))
  }

  var idle: Bool { session == nil && !reviewing }
  var canStart: Bool { idle && saved.count < Self.maxRoutines }

  mutating func start() {
    guard canStart else { return }
    session = UUID()
  }

  mutating func record(_ step: Step) {
    guard session != nil, draft.count < Self.maxSteps else { return }
    draft.append(step)
    if draft.count == Self.maxSteps { stop() }
  }

  /// A delayed helper receipt is valid only for the session that requested it.
  mutating func verified(_ step: Step, for ticket: UUID?) {
    guard let ticket, session == ticket else { return }
    record(step)
  }

  mutating func stop() {
    guard session != nil else { return }
    session = nil
    reviewing = true
  }

  mutating func preview(_ steps: [Step]) {
    guard canStart, !steps.isEmpty else { return }
    draft = Array(steps.prefix(Self.maxSteps))
    reviewing = true
  }

  mutating func edit(_ id: UUID) {
    guard idle, let item = saved.first(where: { $0.id == id }) else { return }
    editing = id
    draft = item.steps
    reviewing = true
  }

  mutating func remove(_ index: Int) {
    guard reviewing, draft.indices.contains(index) else { return }
    draft.remove(at: index)
  }

  mutating func moveUp(_ index: Int) {
    guard reviewing, index > 0, draft.indices.contains(index) else { return }
    draft.swapAt(index - 1, index)
  }

  mutating func discard() {
    session = nil
    reviewing = false
    editing = nil
    draft = []
  }

  @discardableResult mutating func save() -> Bool {
    guard reviewing, !draft.isEmpty else { return false }
    if let editing {
      guard let index = saved.firstIndex(where: { $0.id == editing }) else { return false }
      saved[index] = Routine(id: editing, steps: draft)
    } else {
      guard saved.count < Self.maxRoutines else { return false }
      saved.append(Routine(id: UUID(), steps: draft))
    }
    discard()
    return true
  }

  mutating func delete(_ id: UUID) {
    guard idle else { return }
    saved.removeAll { $0.id == id }
  }
}
