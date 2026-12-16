import Foundation

/// A route specifies what the owner reviewed. Never turn a model answer or
/// screen text into a URL, bundle identifier, message recipient or tap.
enum PhoneCommand: Equatable {
  case map(String, String)
  case lookup(Service, String)
  case website(String)
  case shortcuts
  case draft(Draft, String)
  enum Service: String, CaseIterable {
    case apps = "App Store", music = "Apple Music", maps = "Maps", web = "Web"
    case instagram = "Instagram"
    case youtube = "YouTube", reddit = "Reddit", pinterest = "Pinterest", github = "GitHub"
    var endpoint: String {
      switch self {
      case .apps: "https://apps.apple.com/search"
      case .music: "https://music.apple.com/search"
      case .maps: "https://maps.apple.com/search"
      case .web: "https://duckduckgo.com/"
      case .instagram: "https://www.instagram.com/"
      case .youtube: "https://www.youtube.com/results"
      case .reddit: "https://www.reddit.com/search/"
      case .pinterest: "https://www.pinterest.com/search/pins/"
      case .github: "https://github.com/search"
      }
    }
    var key: String {
      switch self {
      case .apps, .music: "term"
      case .maps: "query"
      case .instagram, .web, .reddit, .pinterest, .github: "q"
      case .youtube: "search_query"
      }
    }
  }
  enum Draft: String { case message = "Messages", email = "Mail", event = "Calendar" }
  static func parse(_ text: String) -> Self? {
    guard safe(text) else { return nil }
    let command = text.replacingOccurrences(
      of: #"(?i)^(?:(?:can|could|would) you )?(?:please )?"#, with: "", options: .regularExpression)
    let lower = command.lowercased()
    if ["open shortcuts", "open shortcuts."].contains(lower) { return .shortcuts }
    func after(_ prefixes: [String]) -> String? {
      for prefix in prefixes where lower.hasPrefix(prefix) {
        let value = String(command.dropFirst(prefix.count)).trimmingCharacters(in: .whitespaces)
        if !value.isEmpty && safe(value) { return value }
      }
      return nil
    }
    for (mode, prefixes) in [
      ("walking", ["walk to ", "walking directions to ", "get walking directions to "]),
      (
        "driving",
        [
          "drive to ", "driving directions to ", "get directions to ", "directions to ",
          "navigate to ",
        ]
      ),
      ("transit", ["transit directions to ", "get transit directions to "]),
    ] {
      if let place = after(prefixes) { return .map(mode, place) }
    }
    if let place = after(["find in maps ", "find on maps ", "search apple maps for "]) {
      return .lookup(.maps, place)
    }
    if let raw = after(["search instagram for ", "find instagram profile ", "open instagram profile "]) {
      return instagram(raw)
    }
    if lower.hasSuffix(" on instagram"), let raw = after(["find ", "open ", "show ", "search for "]) {
      return instagram(String(raw.dropLast(" on instagram".count)))
    }
    for (name, service) in [
      ("youtube", Service.youtube), ("you tube", .youtube), ("reddit", .reddit),
      ("pinterest", .pinterest), ("github", .github), ("git hub", .github),
    ] {
      if let term = after(["search \(name) for ", "search on \(name) for "]) {
        return socialSearch(service, term)
      }
      let suffix = " on " + name
      if let phrase = after(["find ", "search for "])?
        .replacingOccurrences(of: #"[ .!?]+$"#, with: "", options: .regularExpression),
        phrase.lowercased().hasSuffix(suffix)
      {
        return socialSearch(service, String(phrase.dropLast(suffix.count)))
      }
    }
    if let term = after(["search the web for ", "search safari for ", "look up "]) {
      return .lookup(.web, term)
    }
    if let term = after(["search music for ", "search apple music for "]) {
      return .lookup(.music, term)
    }
    if let term = after(["search app store for ", "search the app store for "]) {
      return .lookup(.apps, term)
    }
    for draft in [Draft.message, .email, .event] {
      let noun = draft == .message ? "message" : (draft == .email ? "email" : "event")
      if let content = after([
        "draft \(noun) ", "draft a \(noun) ", "draft an \(noun) ", "new \(noun) titled ",
        "compose \(noun) ",
      ]) {
        return .draft(draft, content)
      }
    }
    if ["wikipedia", "open wikipedia", "browse wikipedia", "open wikipedia."].contains(lower) {
      return .website("www.wikipedia.org")
    }
    if let candidate = after(["browse "]) {
      let site = candidate.lowercased().replacingOccurrences(of: " dot ", with: ".")
      if validHost(site) { return .website(site) }
    }
    if let candidate = after(["open website ", "go to ", "open "]) {
      let site = candidate.lowercased().replacingOccurrences(
        of: #"^https://"#, with: "", options: .regularExpression)
      if validHost(site) { return .website(site) }
    }
    return nil
  }
  private static func instagram(_ raw: String) -> Self? {
    let handle = raw.hasPrefix("@") ? String(raw.dropFirst()) : raw
    guard (1...30).contains(handle.utf8.count),
      handle.range(of: #"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*$"#, options: .regularExpression) != nil,
      !["accounts","direct","p","reels","explore","stories","settings","oauth"].contains(handle.lowercased()) else { return nil }
    return .lookup(.instagram, handle.lowercased())
  }
  private static func socialSearch(_ service: Service, _ query: String) -> Self? {
    let term = query.trimmingCharacters(in: .whitespaces)
    guard safe(term), term.range(
      of: #"(?i)(?:\b(?:and|then)|[,;])\s+(?:post|comment|reply|send|share|subscribe|like|follow|log in|sign in)\b"#,
      options: .regularExpression) == nil
    else { return nil }
    return .lookup(service, term)
  }
  var requiresInstalledApp: Bool {
    switch self {
    case .lookup(.instagram, _), .lookup(.youtube, _), .lookup(.reddit, _), .lookup(.pinterest, _), .lookup(.github, _): true
    default: false
    }
  }
  static func safe(_ text: String) -> Bool {
    !text.isEmpty && text.count <= 500
      && !text.unicodeScalars.contains {
        $0.properties.isBidiControl || CharacterSet.controlCharacters.contains($0)
          || CharacterSet.newlines.contains($0)
      }
  }
  static func validHost(_ host: String) -> Bool {
    host.count <= 253 && !host.hasSuffix(".local") && !host.hasSuffix(".localhost")
      && !host.contains("xn--")
      && host.range(
        of: #"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"#,
        options: .regularExpression) != nil
  }
  var url: URL? {
    var parts: URLComponents?
    switch self {
    case .website(let host):
      return Self.validHost(host) ? URL(string: "https://" + host + "/") : nil
    case .shortcuts: return URL(string: "shortcuts://")
    case .lookup(let provider, let term):
      guard Self.safe(term) else { return nil }
      if provider == .instagram {
        guard Self.instagram(term) == self else { return nil }
        return URL(string: provider.endpoint + term + "/")
      }
      if requiresInstalledApp && Self.socialSearch(provider, term) != self { return nil }
      parts = URLComponents(string: provider.endpoint)
      parts?.queryItems = [URLQueryItem(name: provider.key, value: term)]
    case .map(let mode, let place):
      guard ["walking", "driving", "transit"].contains(mode), Self.safe(place) else { return nil }
      parts = URLComponents(string: "https://maps.apple.com/directions")
      parts?.queryItems = [
        URLQueryItem(name: "destination", value: place), URLQueryItem(name: "mode", value: mode),
      ]
    case .draft: return nil
    }
    if var route = parts {
      route.percentEncodedQuery = route.percentEncodedQuery?.replacingOccurrences(
        of: "+", with: "%2B")
      return route.url
    }
    return nil
  }
  var title: String {
    switch self {
    case .draft(let kind, _): "Open a \(kind.rawValue) draft?"
    case .lookup(let provider, _): "Search \(provider == .web ? "DuckDuckGo" : provider.rawValue)?"
    case .map: "Open directions in Maps?"
    case .website: "Open outside Moot?"
    case .shortcuts: "Open Shortcuts?"
    }
  }
  var detail: String {
    switch self {
    case .draft(let kind, let value):
      kind == .event
        ? "Event title\n\(value)\n\nChoose the time and save in Calendar."
        : "\(value)\n\nChoose recipients and send it yourself in the editor."
    case .lookup(let provider, let term):
      requiresInstalledApp ? "Send this search to the \(provider.rawValue) app.\n\n\(term)" : term
    case .map(let mode, let place):
      "\(mode.capitalized) directions to \(place). Maps may use your location."
    case .website(let host): "https://\(host)/"
    case .shortcuts: "Open the Shortcuts app without running a shortcut."
    }
  }
}

/// Exact phrases and translation targets are separate opt-ins. Old bindings
/// decode with a nil language and never start forwarding user input.
/// Editing a binding cannot silently change an existing review.
struct ShortcutBinding: Codable, Identifiable, Equatable {
  let id: UUID
  let phrase: String
  let name: String
  let translationLanguage: String?

  static func validLanguage(_ text: String) -> Bool {
    text.count <= 48
      && text.range(
        of: #"^[\p{L}\p{M}]+(?:[ -][\p{L}\p{M}]+){0,3}$"#, options: .regularExpression) != nil
      && PhoneCommand.safe(text)
  }
  static func normalize(_ text: String) -> String {
    text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
      .trimmingCharacters(in: CharacterSet(charactersIn: ".!?"))
  }
  init?(phrase: String, name: String, translation: Bool = false) {
    let value = Self.normalize(phrase)
    let shortcut = name.trimmingCharacters(in: .whitespaces)
    guard PhoneCommand.safe(phrase), !value.isEmpty, value.count <= 100,
      ![
        "stop", "cancel", "confirm", "yes", "no", "run once", "approve", "never mind", "nevermind",
        "stop speaking",
      ].contains(value),
      PhoneAction.shortcut(name: shortcut, input: nil).valid
    else { return nil }
    let target = phrase.trimmingCharacters(in: .whitespaces)
    if translation && (!Self.validLanguage(target) || !Snapshot.canReadAloud(shortcut)) {
      return nil
    }
    id = UUID()
    self.translationLanguage = translation ? target : nil
    self.phrase = translation ? "translate … into " + value : value
    self.name = shortcut
  }
  static func resolve(_ text: String, in items: [Self]) -> PhoneAction? {
    guard PhoneCommand.safe(text) else { return nil }
    let matches = items.filter { $0.translationLanguage == nil && $0.phrase == normalize(text) }
    guard matches.count == 1, let match = matches.first,
      Self(phrase: match.phrase, name: match.name) != nil
    else { return nil }
    return .shortcut(name: match.name, input: nil)
  }
}
