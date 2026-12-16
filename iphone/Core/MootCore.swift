import CoreGraphics
import Foundation

struct Work: Codable, Identifiable, Equatable {
  let id: UUID
  var title: String
  enum State: String, Codable { case active, queued, paused, finished }
  var state: State
}

struct Board: Codable, Equatable {
  private(set) var items: [Work] = []
  var active: Work? { items.first { $0.state == .active } }
  @discardableResult mutating func add(_ name: String) -> Bool {
    let text = name.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !text.isEmpty, text.count <= 160, items.count < 100 else { return false }
    items.append(Work(id: UUID(), title: text, state: active == nil ? .active : .queued))
    return true
  }
  @discardableResult mutating func resume(_ id: UUID) -> Bool {
    guard let target = items.firstIndex(where: { $0.id == id }), items[target].state != .finished
    else { return false }
    pause()
    items[target].state = .active
    return true
  }
  mutating func pause() {
    for i in items.indices where items[i].state == .active { items[i].state = .paused }
  }
  mutating func finish(_ id: UUID) {
    guard let index = items.firstIndex(where: { $0.id == id && $0.state == .active }) else {
      return
    }
    items[index].state = .finished
    if let next = items.firstIndex(where: { $0.state == .queued }) { items[next].state = .active }
  }
  mutating func restore() { pause() }
  mutating func clearFinished() { items.removeAll { $0.state == .finished } }
}

enum Request: Equatable {
  case speak(String)
  case slower, faster, stop, photo, readPhoto
  case locate(String)
  case current
  case add(String)
  case resume(Int?)
  case pause, finish, list
  case replace(String)
  case append(String)
  case readNote, share, calendar
  case maps(String)
  case guidance
  case conversation(String)

  static func parse(_ raw: String) -> Self {
    let input = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    let text = input.lowercased().replacingOccurrences(of: "’", with: "'").trimmingCharacters(
      in: CharacterSet(charactersIn: ".!?"))
    switch text {
    case "stop", "stop speaking", "cancel", "never mind", "nevermind": return .stop
    case "slower", "speak slower", "read slower": return .slower
    case "faster", "speak faster": return .faster
    case "what about now", "choose a screenshot", "new screenshot", "choose photo",
      "update screenshot":
      return .photo
    case "what's on screen", "what is on my screen", "what is on screen", "what's on my screen":
      return .current
    case "read this", "read screenshot", "read the screenshot", "read photo": return .readPhoto
    case "pause", "pause task", "pause this task": return .pause
    case "resume", "resume task", "resume the first task":
      return .resume(text.contains("first") ? 1 : nil)
    case "finish", "finish task", "finish this task", "mark task done": return .finish
    case "list tasks", "show tasks", "my tasks", "what am i working on": return .list
    case "read my note", "read note", "read it back": return .readNote
    case "share note", "share my note": return .share
    case "new event", "draft an event", "add an event", "create a calendar event": return .calendar
    default: break
    }
    if text.hasPrefix("resume task "), let n = Int(text.dropFirst(12)), n > 0 { return .resume(n) }
    for (prefix, build) in [
      ("add task ", Request.add), ("start a task ", Request.add), ("new task ", Request.add),
      ("queue ", Request.add), ("add to note ", Request.append), ("append ", Request.append),
      ("replace note with ", Request.replace), ("take a note ", Request.replace),
      ("note ", Request.replace),
      ("read aloud ", Request.speak), ("say ", Request.speak),
      ("find on screenshot ", Request.locate),
      ("circle ", Request.locate), ("show on map ", Request.maps),
      ("search maps for ", Request.maps),
    ] {
      if input.lowercased().hasPrefix(prefix) {
        let value = String(input.dropFirst(prefix.count)).trimmingCharacters(
          in: .whitespacesAndNewlines)
        if !value.isEmpty { return build(value) }
      }
    }
    if text.range(
      of:
        #"\b(tap|click|swipe|type|drag|scroll|open|launch|send|buy|pay|submit|delete|transfer|install|unlock|sign in|approve|disable|enable|post|publish|order|call|email|text|message|download|minimize)\b"#,
      options: .regularExpression) != nil
    {
      return .guidance
    }
    return .conversation(input)
  }
}

struct Snapshot: Equatable {
  struct Line: Equatable {
    let text: String
    let bounds: CGRect
  }
  let id: UUID
  let lines: [Line]
  let created: Date
  func matches(_ term: String) -> [Line] {
    let query = term.trimmingCharacters(in: .whitespacesAndNewlines)
    if query.isEmpty { return [] }
    let exact = lines.filter { $0.text.caseInsensitiveCompare(query) == .orderedSame }
    return exact.isEmpty ? lines.filter { $0.text.localizedCaseInsensitiveContains(query) } : exact
  }
  func fresh(at time: Date) -> Bool { (0..<120).contains(time.timeIntervalSince(created)) }
  static func canReadAloud(_ text: String) -> Bool {
    text.range(
      of:
        #"(?i)(passcode|password|one.time.code|security code|verification code|private key|api.key|access token|\b\d{4,}\b|(?:\d[ -]?){12,})"#,
      options: .regularExpression) == nil
  }
}

enum External: Equatable {
  case phone(PhoneAction)
  case translation(TranslationRequest)
  case chat(ChatRequest)
  case writeReply(ChatRequest)
  case shareReply(String)
  case destination(PhoneCommand)
  case addressed(DirectMessage)
  case sendViaShortcut(DirectMessage)
  case share(String)
  case maps(String)
  case event
  case replace(String)
  var title: String {
    switch self {
    case .translation: "Run translation?"
    case .chat(let request): request.planning ? "Check action with provider?" : "Send question?"
    case .writeReply: "Ask for a draft?"
    case .shareReply: "Choose a sharing app?"
    case .addressed: "Open Messages draft?"
    case .sendViaShortcut: "Send via Shortcut"
    case .destination(let action): action.title
    case .phone(let action): action.title
    case .share: "Open the share sheet for this note?"
    case .event: "Open a new calendar draft?"
    case .maps: "Send this search to Maps?"
    case .replace: "Replace your note?"
    }
  }
  var detail: String {
    switch self {
    case .translation(let request): request.detail
    case .chat(let question), .writeReply(let question): question.detail
    case .shareReply(let body): "\(body)\n\nChoose the app and recipient yourself. Moot will not send or post."
    case .addressed(let message): message.detail
    case .sendViaShortcut(let m):
      "To " + m.name + " · " + m.number + "\n\n" + m.body + "\n\nMoot will give this number and message to “Moot Send Message”. The shortcut can send immediately. Check the recipient."
    case .destination(let action): action.detail
    case .phone(let action): action.detail
    case .share(let value), .maps(let value), .replace(let value): value
    case .event: "Review and save it in the calendar editor."
    }
  }
}
struct Approval: Identifiable, Equatable {
  let id = UUID()
  let action: External
  let revision: UUID
  let issued: Date
  static func consume(_ offer: inout Self?, id: UUID, revision: UUID, now: Date) -> External? {
    guard let item = offer, item.id == id else { return nil }
    offer = nil
    guard item.revision == revision, (0..<45).contains(now.timeIntervalSince(item.issued)) else {
      return nil
    }
    return item.action
  }
}
