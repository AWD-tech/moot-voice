import FoundationModels
import MessageUI
import PhotosUI
import SwiftUI

@MainActor final class Assistant: ObservableObject {
  private let phone = PhoneActions()
  let calculator = CalculatorSession()
  private var calculatorResult: String?
  @Published var deviceRequest: DeviceCommand?
  @AppStorage("chatProvider") private var savedProvider = ""
  @AppStorage("providerNames") private var savedNames = Data()
  var provider: ChatProvider {
    get { ChatProvider(rawValue: savedProvider) ?? (useModel && available ? .apple : .off) }
    set {
      objectWillChange.send()
      cancel()
      previous = []
      savedProvider = newValue.rawValue
    }
  }
  private var names: [String: String] {
    (try? JSONDecoder().decode([String: String].self, from: savedNames)) ?? [:]
  }
  var providerShortcut: String {
    get { names[provider.rawValue] ?? provider.suggestedName }
    set {
      objectWillChange.send()
      var updated = names
      updated[provider.rawValue] = String(newValue.prefix(120))
      savedNames = (try? JSONEncoder().encode(updated)) ?? savedNames
    }
  }
  @Published var settings = false
  @Published var showProviderSetup = false
  @Published private(set) var waitingForShortcut = false
  private var exchange = TextExchange()
  private var shortcutExpiry: Task<Void, Never>?
  private var handoff = UUID()
  @Published var replyDraft: ReplyDraft?
  private var writingVia: (ChatProvider, String)?
  private var waitingTranslation: TranslationRequest?
  private var recentTranslation: RecentTranslation?
  private var forgetTranslation: Task<Void, Never>?
  private func forgetSource() {
    forgetTranslation?.cancel()
    forgetTranslation = nil
    recentTranslation = nil
  }
  private func rememberSource(_ source: String) {
    forgetSource()
    recentTranslation = RecentTranslation(source: source, returned: Date())
    forgetTranslation = Task { [weak self] in
      try? await Task.sleep(for: .seconds(90))
      if !Task.isCancelled { self?.forgetSource() }
    }
  }
  private func endShortcut() {
    shortcutExpiry?.cancel()
    shortcutExpiry = nil
    handoff = UUID()
    waitingTranslation = nil
    writingVia = nil
    exchange.cancel()
    waitingForShortcut = false
  }
  func callback(_ url: URL) {
    guard !busy, offer == nil, sheet == nil, !settings else { return }
    if let response = exchange.receive(url) {
      let translation = waitingTranslation
      let writer = writingVia
      endShortcut()
      if let writer {
        guard provider == writer.0, providerShortcut == writer.1 else { return }
        if case .answer(let text) = response { acceptDraft(text) }
        else { reply(response.text, read: false) }
        return
      }
      if let translation {
        guard bindings.contains(translation.binding) else { return }
        request = "\(translation.language) · \(translation.binding.name)"
        if case .answer(let result) = response {
          rememberSource(translation.source)
          reply(result)
        } else {
          reply(response.text, read: false)
        }
        return
      }
      request = provider == .other ? providerShortcut : provider.rawValue
      if case .answer = response { reply(response.text) } else { reply(response.text, read: false) }
      return
    }
    guard !waitingForShortcut, let status = phone.handle(url) else { return }
    reply(status, read: false)
  }
  private func ask(_ question: ChatRequest, drafting: Bool = false) {
    guard provider == question.provider, providerShortcut == question.name,
      let url = exchange.begin(question)
    else {
      reply("Check the chat shortcut in Settings.", read: false)
      return
    }
    if drafting { writingVia = (provider, providerShortcut) }
    launch(url)
  }
  private func translate(_ request: TranslationRequest) {
    guard bindings.contains(request.binding), let url = exchange.begin(request) else {
      reply("The translation shortcut changed. Ask again.", read: false)
      return
    }
    waitingTranslation = request
    launch(url)
  }
  private func launch(_ url: URL) {
    let id = UUID()
    handoff = id
    waitingForShortcut = true
    reply("Waiting for Shortcuts…", read: false)
    shortcutExpiry = Task { [weak self] in
      try? await Task.sleep(for: .seconds(120))
      guard let self, !Task.isCancelled, self.handoff == id else { return }
      self.endShortcut()
      self.reply(TextExchange.Outcome.expired.text, read: false)
    }
    openShortcut(url) { [weak self] opened in
      guard let self, !opened, self.handoff == id else { return }
      self.endShortcut()
      self.reply("Couldn’t open Shortcuts. Check that it’s installed.", read: false)
    }
  }
  @Published private(set) var capture = SpokenDraft()
  private var away = false
  func startDraft() {
    guard input.isEmpty else {
      reply("Send or clear your draft first.", read: false)
      return
    }
    cancel()
    selected = 0
    capture.startCapture()
    voice.toggle()
  }
  private func presentDraft() {
    guard capture.armed, !voice.listening else { return }
    guard let text = capture.take(), input.isEmpty else {
      reply("No new voice draft.", read: false)
      return
    }
    input = text
    reply("Review your words, then tap Send.", read: false)
  }
  func foreground() {
    away = false
    calculator.becameActive()
    if let receipt = calculatorResult { answer = receipt; calculatorResult = nil }
    presentDraft()
  }
  func protect() {
    calculator.suspendPairing()
    replyDraft = nil
    calculatorResult = nil
    cancel()
    clearImage()
    request = ""
    answer = "Ready"
    lastSpoken = ""
    previous = []
  }
  @Published private(set) var bindings: [ShortcutBinding] = []
  func canAdd(phrase: String, name: String, translation: Bool = false) -> Bool {
    guard let candidate = ShortcutBinding(phrase: phrase, name: name, translation: translation),
      bindings.count < 64
    else {
      return false
    }
    return !bindings.contains(where: { $0.phrase == candidate.phrase })
  }
  func addBinding(phrase: String, name: String, translation: Bool = false) -> Bool {
    guard canAdd(phrase: phrase, name: name, translation: translation),
      let item = ShortcutBinding(phrase: phrase, name: name, translation: translation)
    else { return false }
    cancel()
    bindings.append(item)
    save()
    return true
  }
  func removeBindings(_ offsets: IndexSet) {
    cancel()
    bindings.remove(atOffsets: offsets)
    save()
  }
  var supervised: Bool {
    let args = ProcessInfo.processInfo.arguments
    guard let i = args.firstIndex(of: "-supervisedSession"), i + 1 < args.count else {
      return false
    }
    return UUID(uuidString: args[i + 1]) != nil
  }
  private(set) var spokenReview: UUID?
  @AppStorage("voiceReview") var voiceReview = false
  @Published var input = ""
  @Published var answer = "How can I help?"
  @Published var request = ""
  @Published var busy = false
  @Published var board = Board()
  @Published var note = ""
  @Published var photo: UIImage?
  @Published var snapshot: Snapshot?
  @Published var highlight: CGRect?
  @Published var offer: Approval?
  @Published var picker = false
  @Published var sheet: Prompt?
  private var approvedSheet: Prompt?
  func didCloseReview() {
    guard let pending = approvedSheet else { return }
    approvedSheet = nil
    sheet = pending
  }
  @Published var selected = 0
  @Published var saveWarning = false
  enum Prompt: Identifiable {
    case share(String)
    case event
    case draft(PhoneCommand.Draft, String)
    var id: Int {
      if case .event = self { return 1 }
      return 0
    }
  }
  @AppStorage("readReplies") var aloud = true
  @AppStorage("speed") var speed = 0.49
  @AppStorage("useModel") var useModel = false
  let voice = Voice()
  private var generation = UUID()
  private var work: Task<Void, Never>?
  private var expiry: Task<Void, Never>?
  private var revision = UUID()
  private var lastSpoken = ""
  private var previous: [String] = []
  private struct Save: Codable {
    var board: Board
    var note: String
    var bindings: [ShortcutBinding]?
  }
  private var file: URL { URL.applicationSupportDirectory.appending(path: "MootWork.json") }
  private let persist: Bool
  typealias OpenShortcut = @MainActor (URL, @escaping @MainActor @Sendable (Bool) -> Void) -> Void
  private let openShortcut: OpenShortcut
  init(
    persist: Bool = true,
    openShortcut: @escaping OpenShortcut = { url, completion in
      guard UIApplication.shared.applicationState == .active else {
        completion(false)
        return
      }
      UIApplication.shared.open(url, options: [:], completionHandler: completion)
    }
  ) {
    self.persist = persist
    self.openShortcut = openShortcut
    if persist && FileManager.default.fileExists(atPath: file.path) {
      do {
        let state = try JSONDecoder().decode(Save.self, from: Data(contentsOf: file))
        board = state.board
        board.restore()
        note = state.note
        bindings = state.bindings ?? []
      } catch { saveWarning = true }
    }
    voice.onText = { [weak self] text in
      guard let self else { return }
      if self.capture.armed {
        self.capture.finish(text)
        if !self.away { self.presentDraft() }
        return
      }
      guard !self.away else { return }
      self.send(text)
      if self.voiceReview {
        self.spokenReview = self.offer?.id
        self.calculator.markReviewSpoken()
      }
    }
  }
  func save() {
    revision = UUID()
    guard persist, !saveWarning else { return }
    do {
      try FileManager.default.createDirectory(
        at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
      let data = try JSONEncoder().encode(Save(board: board, note: note, bindings: bindings))
      try data.write(to: file, options: [.atomic, .completeFileProtection])
    } catch { saveWarning = true }
  }
  var available: Bool {
    if #available(iOS 26, macCatalyst 26, *) {
      if case .available = SystemLanguageModel.default.availability { return true }
    }
    return false
  }
  func cancel() {
    forgetSource()
    interrupt()
  }
  private func interrupt() {
    calculator.cancelCommand()
    calculatorResult = nil
    endShortcut()
    phone.invalidate()
    cancelLocal()
  }
  private func cancelLocal() {
    capture = SpokenDraft()
    showProviderSetup = false
    work?.cancel()
    work = nil
    generation = UUID()
    voice.stop()
    busy = false
    offer = nil
    approvedSheet = nil
    spokenReview = nil
  }
  func clearImage() {
    expiry?.cancel()
    photo = nil
    snapshot = nil
    highlight = nil
    if answerFromImage {
      answer = "Choose a new screenshot."
      lastSpoken = ""
      answerFromImage = false
      voice.stop()
    }
  }
  private var answerFromImage = false
  func background() {
    away = true
    calculator.pauseChecks()
    replyDraft = nil
    forgetSource()
    if !capture.leave(recording: voice.capturing) { cancelLocal() }
    clearImage()
    request = ""
    answer = waitingForShortcut ? "Waiting for Shortcuts…" : "Ready"
    lastSpoken = ""
    previous = []
  }
  func talk() {
    if voice.listening {
      voice.finish()
      return
    }
    interrupt()
    selected = 0
    voice.toggle()
  }
  func reply(_ text: String, read: Bool = true, force: Bool = false) {
    answerFromImage = false
    answer = text
    lastSpoken = read ? text : ""
    if read && (aloud || force) { voice.speak(text, rate: Float(speed)) }
  }
  func send(_ raw: String) {
    let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !text.isEmpty else { return }
    let source = recentTranslation?.text(at: Date())
    let draftCommand = ReplyDraft.parse(text, editing: replyDraft != nil)
    cancel()
    input = ""
    selected = 0
    request = text
    if text.count > 2000 {
      reply("Use a shorter request.")
      return
    }
    if let draftCommand {
      request = "Reply draft"
      switch draftCommand {
      case .edit:
        replyDraft = replyDraft ?? ReplyDraft()
        reply("Paste or dictate the message to answer. I can’t read an unseen conversation.", read: false)
      case .suggest(let source):
        replyDraft = ReplyDraft(source: source)
        suggestReply()
      case .literal(let body):
        replyDraft = ReplyDraft(body: body)
        routeDraft(share: false)
      case .messages: routeDraft(share: false)
      case .share: routeDraft(share: true)
      case .discard: replyDraft = nil; reply("Draft discarded.", read: false)
      case .invalid: reply("Use one short line without passwords or codes.", read: false)
      }
      return
    }
    replyDraft = nil
    if Request.parse(text) != .stop, let binding = ShortcutBinding.resolve(text, in: bindings) {
      review(.phone(binding))
      return
    }
    // Existing chat users keep their selected provider until they opt into
    // translation shortcuts. Never reroute a missing language to another service.
    if bindings.contains(where: { $0.translationLanguage != nil }) || provider == .off,
      let match = TranslationRequest.parse(text, bindings: bindings, previous: source)
    {
      switch match {
      case .review(let request): review(.translation(request))
      case .clarify(let message): reply(message)
      }
      return
    }
    if let route = PhoneCommand.parse(text) {
      review(.destination(route))
      return
    }
    if let action = PhoneAction.parse(text) {
      review(.phone(action))
      return
    }
    if text.range(
      of: #"(?i)^(?:please )?(?:remind me|add (?:a )?reminder|run (?:my )?shortcut)\b"#,
      options: .regularExpression) != nil
    {
      reply("Use a named shortcut or an undated reminder. I haven’t run anything.")
      return
    }
    if let action = DeviceCommand.parse(text) {
      if supervised {
        deviceRequest = action
        selected = 3
      } else if action.app != .calculator && calculator.available {
        calculator.review(action) { [weak self] message in
          guard let self else { return }
          if self.away { self.calculatorResult = message }
          else { self.reply(message, read: false) }
        }
        if calculator.pendingReview != nil {
          reply("Review the request in Phone.", read: false)
          selected = 3
        }
      } else if action.app == .calculator && calculator.available &&
          text.localizedCaseInsensitiveContains("calculator") {
        busy = true
        reply("Opening Calculator.")
        calculator.perform(action) { [weak self] message in
          guard let self else { return }
          self.busy = false
          if self.away { self.calculatorResult = message }
          else { self.reply(message, read: false) }
        }
      } else if let issue = calculator.connectionIssue,
        action.app != .calculator || text.localizedCaseInsensitiveContains("calculator") {
        if let math = action.arithmetic {
          reply("\(math.expression) = \(math.result) in Moot. Calculator stayed closed. \(issue)")
        } else {
          reply(issue)
        }
      } else if let math = action.arithmetic {
        let status =
          text.localizedCaseInsensitiveContains("calculator")
          ? " Calculated in Moot. I didn’t open Calculator." : ""
        reply("\(math.expression) = \(math.result)\(status)")
      } else if action == .show(.calculator) {
        reply("Open Calculator with a linked shortcut or choose Pair App Control in Phone.")
      } else if case .show(let app) = action {
        reply(
          "To open \(app.rawValue), pair App Control in Phone or link an Open App shortcut."
        )
      } else {
        reply(
          NativeGuide.instructions(text)
            ?? "This needs a supervised session. You can also link this phrase to a shortcut in Phone.",
          read: false)
      }
      return
    }
    let command = Request.parse(text)
    switch command {
    case .stop:
      calculator.cancel()
      voice.cue(.stop)
      reply("Stopped.", read: false)
    case .slower, .faster:
      speed = min(0.62, max(0.3, speed + (command == .slower ? -0.05 : 0.05)))
      if lastSpoken.isEmpty {
        reply("Speech rate adjusted.")
      } else {
        voice.speak(lastSpoken, rate: Float(speed))
      }
    case .speak(let value): reply(value, force: true)
    case .add(let title):
      guard board.add(title) else {
        reply("Choose a shorter task or clear finished work.")
        return
      }
      save()
      reply(board.items.last?.state == .active ? "Task started." : "Task queued.")
    case .pause:
      guard board.active != nil else {
        reply("No active task.")
        return
      }
      board.pause()
      save()
      reply("Task paused.")
    case .resume(let n):
      let target = n.map { $0 - 1 } ?? board.items.firstIndex(where: { $0.state == .paused })
      guard let i = target, board.items.indices.contains(i), board.resume(board.items[i].id) else {
        reply("Choose a paused or queued task by number.")
        return
      }
      save()
      reply("Resumed \(board.items[i].title).")
    case .finish:
      guard let id = board.active?.id else {
        reply("No active task.")
        return
      }
      board.finish(id)
      save()
      reply(board.active.map { "Next up, \($0.title)." } ?? "Task finished.")
    case .list:
      reply(
        board.items.isEmpty
          ? "No tasks yet."
          : board.items.enumerated().map {
            "\($0.offset+1). \($0.element.title) · \($0.element.state.rawValue)"
          }.joined(separator: "\n"))
    case .replace(let value):
      if note.isEmpty {
        note = value
        save()
        reply(saveWarning ? "Note is in memory only." : "Note saved.")
      } else {
        review(.replace(value))
      }
    case .append(let value):
      guard note.count + value.count < 16000 else {
        reply("That note is full.")
        return
      }
      note += (note.isEmpty ? "" : "\n") + value
      save()
      reply(saveWarning ? "Note is in memory only." : "Note updated.")
    case .readNote: reply(note.isEmpty ? "Your note is empty." : note, force: true)
    case .share: if note.isEmpty { reply("Your note is empty.") } else { review(.share(note)) }
    case .calendar: review(.event)
    case .maps(let place): review(.maps(place))
    case .photo: choose()
    case .current:
      reply("I can read a screenshot you choose. I can’t see a live screen.", read: false)
    case .readPhoto, .locate:
      guard let snapshot, snapshot.fresh(at: Date()) else {
        choose()
        return
      }
      if case .locate(let term) = command {
        let lines = snapshot.matches(term)
        highlight = lines.count == 1 ? lines[0].bounds : nil
        reply(
          lines.count == 1
            ? "Marked on your screenshot."
            : (lines.isEmpty ? "No match on this image." : "Several matches. Use a longer phrase."))
      } else {
        let text = snapshot.lines.map(\.text).joined(separator: "\n")
        reply(text.isEmpty ? "No readable text." : String(text.prefix(2000)), force: true)
      }
      answerFromImage = true
    case .guidance:
      reply(
        NativeGuide.instructions(text)
          ?? "Use Voice Control for taps, or link this phrase to a shortcut in Phone.", read: false)
    case .conversation(let question): converse(question)
    }
  }
  private func review(_ action: External) {
    reply("Review this request before continuing.", read: false)
    offer = Approval(action: action, revision: revision, issued: Date())
  }
  /// Decisions come from a second recording. A correction can propose a
  /// different language, but always needs its own fresh review.
  func decide(_ text: String, id: UUID) -> Bool {
    guard let item = offer, item.id == id else { return false }
    switch ShortcutBinding.normalize(text) {
    case "run once": confirm(id)
    case "cancel", "stop", "never mind", "nevermind":
      cancel()
      reply("Cancelled.", read: false)
    default:
      guard case .translation(let old) = item.action,
        let match = TranslationRequest.parse(text, bindings: bindings, previous: old.source)
      else { return false }
      guard Approval.consume(&offer, id: id, revision: revision, now: Date()) != nil else {
        reply("Review expired. Ask again.", read: false)
        return true
      }
      switch match {
      case .review(let changed):
        review(.translation(changed))
        if voiceReview { spokenReview = offer?.id }
      case .clarify(let message): reply(message)
      }
    }
    return true
  }
  func confirm(_ id: UUID) {
    guard let action = Approval.consume(&offer, id: id, revision: revision, now: Date()) else {
      reply("Review expired. Ask again.")
      return
    }
    voice.cue(.confirm)
    switch action {
    case .translation(let translation): translate(translation)
    case .chat(let question): ask(question)
    case .writeReply(let question):
      guard replyDraft?.prompt == question.text, replyDraft?.body == "" else {
        reply("Your draft changed. Review it again.", read: false)
        return
      }
      ask(question, drafting: true)
    case .shareReply(let body):
      guard replyDraft?.body == body, ReplyDraft.valid(body) else {
        reply("Your draft changed. Review it again.", read: false)
        return
      }
      approvedSheet = .share(body)
      reply("Choose where to share your draft.", read: false)
    case .destination(let destination):
      if case .draft(let kind, let text) = destination {
        if kind == .message, let draft = replyDraft, draft.body != text {
          reply("The draft changed. Review it again.", read: false)
          return
        }
        if kind == .message && !MFMessageComposeViewController.canSendText() {
          reply("Messages is unavailable on this device.")
          return
        }
        if kind == .email && !MFMailComposeViewController.canSendMail() {
          reply("Mail needs a configured account.")
          return
        }
        approvedSheet = .draft(kind, text)
        reply("Review the draft in the editor.", read: false)
        return
      }
      guard let url = destination.url, UIApplication.shared.applicationState == .active else {
        reply("Couldn’t open this request.")
        return
      }
      let activeID = generation
      let options: [UIApplication.OpenExternalURLOptionsKey: Any] =
        destination.requiresInstalledApp ? [.universalLinksOnly: true] : [:]
      UIApplication.shared.open(url, options: options) { [weak self] opened in
        guard let self, self.generation == activeID else { return }
        self.reply(
          opened
            ? "iOS accepted the request. Check the destination."
            : (destination.requiresInstalledApp ? "The app didn’t accept this search. No browser was opened."
              : "iOS couldn’t open the destination."), read: false)
      }
    case .phone(let action):
      let activeID = generation
      let reviewedRevision = revision
      reply("Checking access…", read: false)
      phone.execute(
        action,
        active: { [weak self] in
          self?.generation == activeID && self?.revision == reviewedRevision
        },
        report: { [weak self] message in
          guard let self, self.generation == activeID else { return }
          self.reply(message)
        })
    case .share(let text):
      guard text == note else {
        reply("The note changed.")
        return
      }
      approvedSheet = .share(text)
      reply("Choose where to share.", read: false)
    case .event:
      approvedSheet = .event
      reply("Review your calendar draft.", read: false)
    case .replace(let text):
      note = text
      save()
      reply(saveWarning ? "Note is in memory only." : "Note replaced.")
    case .maps(let query):
      var location = URLComponents(string: "https://maps.apple.com/")
      location?.queryItems = [URLQueryItem(name: "q", value: query)]
      guard let url = location?.url else {
        reply("Invalid search.")
        return
      }
      let id = generation
      UIApplication.shared.open(url) { [weak self] ok in
        guard let self, self.generation == id else { return }
        self.reply(ok ? "Search opened. Check the results." : "Maps didn’t open.", read: false)
      }
    }
  }
  func finishEditor(_ status: String) {
    sheet = nil
    reply(status, read: false)
  }
  func choose() {
    cancel()
    clearImage()
    selected = 0
    picker = true
    reply("Select a screenshot. It stays on this device.", read: false)
  }
  func scan(_ item: PhotosPickerItem) {
    cancel()
    clearImage()
    busy = true
    let id = generation
    work = Task {
      do {
        guard let data = try await item.loadTransferable(type: Data.self), id == generation else {
          throw ImageReader.Failure.invalid
        }
        let (image, reading) = try await ImageReader.read(data)
        guard id == generation else { return }
        busy = false
        photo = image
        snapshot = reading
        reply(
          "Found \(reading.lines.count) lines. Say “Read this” or “Circle” followed by a label.",
          read: false)
        expiry = Task {
          try? await Task.sleep(for: .seconds(120))
          if !Task.isCancelled && self.snapshot?.id == reading.id { self.clearImage() }
        }
      } catch {
        if generation == id {
          busy = false
          reply("Couldn’t read this image. Choose another one.")
        }
      }
    }
  }
  func routeDraft(share: Bool) {
    guard !busy, !waitingForShortcut, let body = replyDraft?.body, ReplyDraft.valid(body) else {
      reply("Enter one short reply without codes or secrets.", read: false)
      return
    }
    review(share ? .shareReply(body) : .destination(.draft(.message, body)))
  }

  private func acceptDraft(_ text: String) {
    let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard ReplyDraft.valid(body) else {
      reply("The suggested reply needs editing. Try a shorter message without sensitive details.", read: false)
      return
    }
    // Provider output stays inert. Only a new user instruction can open an editor.
    replyDraft = ReplyDraft(body: body)
    reply("Check the draft. Say “Use this in Messages” or “Share this reply”.", read: false)
  }

  func suggestReply() {
    guard !busy, !waitingForShortcut, replyDraft?.body == "",
      let prompt = replyDraft?.prompt else {
      reply("Use a short message without codes. Clear any previous draft first.", read: false)
      return
    }
    if provider.external {
      let chat = ChatRequest(provider: provider, name: providerShortcut, text: prompt)
      guard chat.valid else { showProviderSetup = true; reply("Check your chat shortcut.", read: false); return }
      review(.writeReply(chat))
    } else if #available(iOS 26, macCatalyst 26, *), provider == .apple, available {
      busy = true
      let id = generation
      work = Task {
        defer { if generation == id { busy = false } }
        do {
          let result = try await LanguageModelSession().respond(to: prompt)
          guard generation == id, replyDraft?.prompt == prompt, replyDraft?.body == "" else { return }
          acceptDraft(result.content)
        } catch {
          if generation == id { reply("Couldn’t draft a reply.", read: false) }
        }
      }
    } else {
      showProviderSetup = true
      reply("Choose a provider for suggestions or dictate your own reply.", read: false)
    }
  }

  private func converse(_ question: String) {
    guard Snapshot.canReadAloud(question) else {
      reply("This may contain private information. Remove codes or secrets first.", read: false)
      return
    }
    if provider.external {
      let chat = ChatRequest(provider: provider, name: providerShortcut, text: question)
      guard chat.valid else {
        showProviderSetup = true
        reply("Check the shortcut name and use one line of up to 500 characters.", read: false)
        return
      }
      review(.chat(chat))
      return
    }
    guard provider == .apple, available else {
      showProviderSetup = true
      reply("Choose a chat provider to ask questions using your account.", read: false)
      return
    }
    if #available(iOS 26, macCatalyst 26, *) {
      busy = true
      let id = generation
      work = Task {
        do {
          let model = LanguageModelSession(
            instructions:
              "Answer briefly in plain language. You are text-only. You cannot see the device, run tools, approve requests, or claim an action happened."
          )
          let result = try await model.respond(
            to: (previous.suffix(4) + ["User: " + question]).joined(separator: "\n"))
          guard id == generation else { return }
          let value = String(result.content.prefix(1200))
          previous = Array((previous + ["User: " + question, "Assistant: " + value]).suffix(4))
          busy = false
          reply(value)
        } catch {
          if generation == id {
            busy = false
            reply("The on-device model could not answer.")
          }
        }
      }
    }
  }
}
