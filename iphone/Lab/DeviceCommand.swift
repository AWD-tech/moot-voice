import Foundation

enum DeviceApp: String, Codable, CaseIterable, Sendable {
  case clock = "Clock"
  case calendar = "Calendar"
  case reminders = "Reminders"
  case notes = "Notes"
  case calculator = "Calculator"
  case maps = "Maps"
  case safari = "Safari"
  case photos = "Photos"
  case music = "Music"
  case appStore = "App Store"
  case books = "Books"
  case compass = "Compass"
  case podcasts = "Podcasts"
  case translate = "Translate"
  case tv = "Apple TV"
  case weather = "Weather"
  case chrome = "Chrome"
  case firefox = "Firefox"
  case googleMaps = "Google Maps"
  case googleTranslate = "Google Translate"
  case chatGPT = "ChatGPT"
  case claude = "Claude"
  case gemini = "Gemini"
  case perplexity = "Perplexity"
  case github = "GitHub"
  case spotify = "Spotify"
  case youtube = "YouTube"
  case youtubeMusic = "YouTube Music"
  case netflix = "Netflix"
  case messages = "Messages"
  case instagram = "Instagram"
  case reddit = "Reddit"
  case x = "X"
  case threads = "Threads"
  case facebook = "Facebook"
  case messenger = "Messenger"
  case tikTok = "TikTok"
  case snapchat = "Snapchat"
  case discord = "Discord"
  case whatsApp = "WhatsApp"
  case telegram = "Telegram"
  case twitch = "Twitch"
  case linkedIn = "LinkedIn"

  // Identifiers are case-sensitive. Check Apple's deployment list for built-in
  // apps and the App Store lookup API's bundleId field for third-party apps.
  var bundle: String {
    switch self {
    case .clock: "com.apple.mobiletimer"
    case .calendar: "com.apple.mobilecal"
    case .reminders: "com.apple.reminders"
    case .notes: "com.apple.mobilenotes"
    case .calculator: "com.apple.calculator"
    case .maps: "com.apple.Maps"
    case .safari: "com.apple.mobilesafari"
    case .photos: "com.apple.mobileslideshow"
    case .music: "com.apple.Music"
    case .appStore: "com.apple.AppStore"
    case .books: "com.apple.iBooks"
    case .compass: "com.apple.compass"
    case .podcasts: "com.apple.podcasts"
    case .translate: "com.apple.Translate"
    case .tv: "com.apple.tv"
    case .weather: "com.apple.weather"
    case .chrome: "com.google.chrome.ios"
    case .firefox: "org.mozilla.ios.Firefox"
    case .googleMaps: "com.google.Maps"
    case .googleTranslate: "com.google.Translate"
    case .chatGPT: "com.openai.chat"
    case .claude: "com.anthropic.claude"
    case .gemini: "com.google.gemini"
    case .perplexity: "ai.perplexity.app"
    case .github: "com.github.stormbreaker.prod"
    case .spotify: "com.spotify.client"
    case .youtube: "com.google.ios.youtube"
    case .youtubeMusic: "com.google.ios.youtubemusic"
    case .netflix: "com.netflix.Netflix"
    case .messages: "com.apple.MobileSMS"
    case .instagram: "com.burbn.instagram"
    case .reddit: "com.reddit.Reddit"
    case .x: "com.atebits.Tweetie2"
    case .threads: "com.burbn.barcelona"
    case .facebook: "com.facebook.Facebook"
    case .messenger: "com.facebook.Messenger"
    case .tikTok: "com.zhiliaoapp.musically"
    case .snapchat: "com.toyopagroup.picaboo"
    case .discord: "com.hammerandchisel.discord"
    case .whatsApp: "net.whatsapp.WhatsApp"
    case .telegram: "ph.telegra.Telegraph"
    case .twitch: "tv.twitch"
    case .linkedIn: "com.linkedin.LinkedIn"
    }
  }

  private static let launchNames: [String: DeviceApp] = {
    var names: [String: DeviceApp] = [
      "apple maps": .maps, "apple music": .music, "apple books": .books,
      "apple podcasts": .podcasts, "apple translate": .translate, "tv": .tv,
      "google chrome": .chrome, "mozilla firefox": .firefox, "google gemini": .gemini,
      "chat gpt": .chatGPT, "chat g p t": .chatGPT, "git hub": .github,
      "you tube": .youtube, "you tube music": .youtubeMusic,
      "apple messages": .messages, "imessage": .messages, "imessages": .messages,
      "i message": .messages, "i messages": .messages, "apple imessage": .messages,
      "insta gram": .instagram, "twitter": .x, "instagram threads": .threads,
      "face book": .facebook, "facebook messenger": .messenger, "tik tok": .tikTok,
      "snap chat": .snapchat, "whats app": .whatsApp, "whatsapp messenger": .whatsApp,
      "telegram messenger": .telegram, "linked in": .linkedIn,
    ]
    for app in allCases { names[app.rawValue.lowercased()] = app }
    return names
  }()

  // Preserve the original shorthand without turning a new topic or provider
  // name such as "Weather" or "Claude" into a request to switch apps.
  private static let shorthand: [DeviceApp] = [
    .clock, .calendar, .reminders, .notes, .calculator, .maps, .safari, .photos, .music,
  ]

  static func launchTarget(_ lower: String) -> DeviceApp? {
    let words = lower.split(separator: " ").joined(separator: " ")
    let prefix = #"^(?:(?:ok(?:ay)?|hey moot),? )?(?:(?:can|could|would|will) you )?(?:please )?(?:open(?: up)?|launch|go (?:to|into)|switch to|take me to|pull up|bring up) (?:the )?"#
    guard let verb = words.range(of: prefix, options: .regularExpression) else {
      return shorthand.first {
        let name = $0.rawValue.lowercased()
        return words == name || words == name + " now"
      }
    }
    // Only strip recognized words around the full name. Never consume a prefix
    // of an unknown app, a bundle identifier, a URL or a second instruction.
    let name = String(words[verb.upperBound...]).replacingOccurrences(
      of: #"(?: for me)?(?: (?:right )?now)?(?:,? please)?$"#,
      with: "", options: .regularExpression)
    // Spoken “Whats App” includes “App” in the name. Try the full alias first.
    if let app = launchNames[name] { return app }
    guard name.hasSuffix(" app") else { return nil }
    return launchNames[String(name.dropLast(4))]
  }
}
enum DeviceCommand: Codable, Equatable, Sendable {
  enum Page: String, CaseIterable, Codable, Sendable {
    case stopwatch = "Stopwatch", world = "World Clock", alarms = "Alarms", timers = "Timers"
  }
  case show(DeviceApp)
  case clock(Page)
  case sum(Int, Int)
  case product(Int, Int)
  case quotient(Int, Int)
  var app: DeviceApp {
    switch self {
    case .show(let app): app
    case .clock: .clock
    case .sum, .product, .quotient: .calculator
    }
  }
  var summary: String {
    switch self {
    case .show(let app): "Open \(app.rawValue)"
    case .clock(let page): "Show \(page.rawValue) in Clock"
    case .sum(let a, let b): "Calculate \(a) + \(b) in Calculator"
    case .product(let a, let b): "Calculate \(a) × \(b) in Calculator"
    case .quotient(let a, let b): "Calculate \(a) ÷ \(b) in Calculator"
    }
  }
  static func parse(_ text: String) -> Self? {
    guard text.utf8.count <= 220,
      !text.unicodeScalars.contains(where: {
        CharacterSet.controlCharacters.contains($0) || CharacterSet.newlines.contains($0)
          || $0.properties.isBidiControl
      })
    else { return nil }
    let lower = text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!?"))
    if let app = DeviceApp.launchTarget(lower) { return .show(app) }
    for page in Page.allCases {
      let name = page.rawValue.lowercased()
      if [
        "open " + name, "show " + name, "show " + name + " in clock", "open " + name + " in clock",
      ].contains(lower) {
        return .clock(page)
      }
    }
    return calculation(lower)
  }

  // Require the whole utterance to describe one operation. Never extract an
  // arithmetic substring from a compound command or accept a trailing action.
  private static func calculation(_ lower: String) -> Self? {
    let speech = lower.replacingOccurrences(of: "’", with: "'")
      .replacingOccurrences(
        of: #"^(?:ok(?:ay)?[,]? +)?(?:(?:can|could|would) you +)?(?:please +)?"#,
        with: "", options: .regularExpression
      )
      .replacingOccurrences(
        of: #"^(?:go (?:to|into)|open|launch|use) (?:the )?calculator(?: app)?[,]? and (?:then )?"#,
        with: "", options: .regularExpression
      )
      .replacingOccurrences(
        of: #" in (?:the )?calculator(?: app)?$"#, with: "", options: .regularExpression)
    let pattern =
      #"^(?:(calculate|multiply|divide|add|what is|what's) +)?([a-z -]+?|[1-9][0-9]{0,2}) *(\+|×|\*|x|÷|/| plus | times | multiplied by | divided by | by ) *([a-z -]+|[1-9][0-9]{0,2})$"#
    guard let regex = try? NSRegularExpression(pattern: pattern),
      let match = regex.firstMatch(in: speech, range: NSRange(speech.startIndex..., in: speech))
    else { return nil }
    func part(_ index: Int) -> String {
      guard let range = Range(match.range(at: index), in: speech) else { return "" }
      return String(speech[range]).trimmingCharacters(in: .whitespaces)
    }
    func operand(_ text: String) -> Int? {
      if let n = Int(text), (1...999).contains(n), String(n) == text { return n }
      let formatter = NumberFormatter()
      formatter.locale = Locale(identifier: "en_US")
      formatter.numberStyle = .spellOut
      guard let n = formatter.number(from: text)?.intValue, (1...999).contains(n),
        let written = formatter.string(from: NSNumber(value: n)),
        written.replacingOccurrences(of: "-", with: " ")
          == text.replacingOccurrences(of: "-", with: " ")
      else { return nil }
      return n
    }
    let verb = part(1)
    let op = part(3)
    guard let a = operand(part(2)), let b = operand(part(4)) else { return nil }
    let general = ["", "calculate", "what is", "what's"].contains(verb)
    if (general || verb == "add") && ["+", "plus"].contains(op) { return .sum(a, b) }
    if (general || verb == "multiply")
      && (["*", "×", "x", "times", "multiplied by"].contains(op)
        || (verb == "multiply" && op == "by"))
    {
      return .product(a, b)
    }
    if (general || verb == "divide")
      && (["/", "÷", "divided by"].contains(op) || (verb == "divide" && op == "by")) && a % b == 0
    {
      return .quotient(a, b)
    }
    return nil
  }

  var arithmetic: (expression: String, button: String, result: Int)? {
    let a: Int
    let b: Int
    switch self {
    case .sum(let x, let y), .product(let x, let y), .quotient(let x, let y): (a, b) = (x, y)
    default: return nil
    }
    guard (1...999).contains(a), (1...999).contains(b) else { return nil }
    switch self {
    case .sum: return ("\(a) + \(b)", "Add", a + b)
    case .product: return ("\(a) × \(b)", "Multiply", a * b)
    case .quotient where a % b == 0: return ("\(a) ÷ \(b)", "Divide", a / b)
    default: return nil
    }
  }
  var valid: Bool { Self.parse(summary) == self }
}

/// Compare the final display line, never a previous result or substring.
/// Allow only unambiguous grouping separators and arithmetic symbols.
enum CalculatorReadback {
  static func isKey(_ key: String, label: String, identifier: String) -> Bool {
    let choices: [String]
    switch key {
    case "Multiply": choices = ["multiply", "times", "multiply by", "multiplication", "×", "x", "multiplykey", "*"]
    case "Divide": choices = ["divide", "divide by", "division", "÷", "/"]
    case "Add": choices = ["add", "plus", "addition", "+"]
    case "Equals": choices = ["equals", "equal", "is equal to", "="]
    default:
      guard key.count == 1, let digit = Int(key), (0...9).contains(digit) else { return false }
      choices = [key, ["zero","one","two","three","four","five","six","seven","eight","nine"][digit]]
    }
    let name = label.trimmingCharacters(in: .whitespacesAndNewlines)
    return choices.contains((name.isEmpty ? identifier : name).lowercased())
  }

  static func matches(_ lines: [String], expected: String) -> Bool {
    if expected == "0", lines.count != 1 { return false }
    guard var last = lines.last, !last.isEmpty, last.utf8.count <= 128 else { return false }
    last = last.lowercased()
    for (word, replacement) in [("multiplied by", "×"), ("times", "×"), ("divided by", "÷"),
                                ("plus", "+"), ("x", "×"), ("*", "×"), ("/", "÷")] {
      last = last.replacingOccurrences(of: word, with: replacement)
    }
    last = last.filter { !$0.isWhitespace }
    if last.range(of: #"^[1-9][0-9]{0,2}(,[0-9]{3})+$"#, options: .regularExpression) != nil {
      last.removeAll { $0 == "," }
    }
    return !expected.isEmpty && last == expected
  }
}
