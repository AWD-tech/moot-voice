import Foundation

struct AppKnowledge: Codable, Equatable {
  struct Guide: Codable, Equatable {
    let name, bundle, version: String
    let labels: [String]
    let checked: Date
  }
  struct Memory: Codable, Equatable {
    let text: String
    let date: Date
  }
  var guides: [String:Guide] = [:]
  var lessons: [String:[Memory]] = [:]
  static func key(_ text: String) -> String {
    text.lowercased().split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
      .trimmingCharacters(in: CharacterSet(charactersIn: ".!?"))
  }
  static func valid(_ s: String) -> Bool {
    !s.isEmpty && s.count <= 320 && Snapshot.canReadAloud(s)
      && s.range(of: #"(?i)\b(pin|secret|token|credential|recovery phrase|cvv|otp|bank account|passphrase|seed phrase|ssn|credit card)\b|[\r\n]"#, options: .regularExpression) == nil
  }
  @discardableResult mutating func remember(_ text: String, for app: String, now: Date = Date()) -> Bool {
    let k = Self.key(app)
    guard Self.valid(text), !k.isEmpty else { return false }
    if lessons[k]?.last?.text != text { lessons[k, default: []].append(.init(text:text, date:now)) }
    return true
  }
  func recall(_ query: String) -> [String] {
    let k = Self.key(query)
    let records = lessons[k] ?? lessons.values.flatMap { $0 }.filter { Self.key($0.text).contains(k) }
    return records.sorted { $0.date > $1.date }.map(\.text)
  }
  static func appName(_ request: String) -> String? {
    let s = key(request)
    guard !s.contains("@"), !s.contains("://"), !s.contains("\n"), valid(s) else { return nil }
    let start = #"^(?:(?:please|can you|could you|hey moot) )*(?:open|launch|learn|study|research|use|teach me|teach moot|how (?:do i|to) use|go to|switch to|scroll(?: through)?|help me use) (?:the )?(?:app )?"#
    let action = s.range(of:#"^(?:(?:please|can you|could you) )?(?:tap|click|find|show|select|play|scroll|navigate|swipe|like|save|how do i|how to) "#,options:.regularExpression)
    let marker = s.range(of:start,options:.regularExpression)
      ?? (action == nil ? nil : s.range(of: #"\b(?:in|on|using|inside) (?:the )?(?:app )?"#, options:[.regularExpression,.backwards]))
    guard let marker else { return nil }
    var name = String(s[marker.upperBound...])
    if let cut = name.range(of: #"(?:[,;]| (?:to|then|and|for|please|now|with|from|my|where|how|at|by|without|app|feed|timeline)\b)"#,options:.regularExpression) {
      name = String(name[..<cut.lowerBound])
    }
    guard !["my","me","this","it","a","the","that","my phone","a note","home","a message","a task","a photo","a video"].contains(name),
      !name.hasPrefix("my "), !name.hasPrefix("a "), !name.hasPrefix("your "),
      name.count <= 52, name.split(separator:" ").count <= 5,
      name.range(of:#"^[\p{L}\p{N}][\p{L}\p{M}\p{N}' &+_-]*$"#, options:.regularExpression) != nil else { return nil }
    return name
  }
}

struct StoreApp: Decodable {
  let trackName, bundleId, version: String
  let screenshotUrls: [URL]
  struct Results: Decodable { let results: [StoreApp] }
  static func match(_ bytes: Data, name: String) throws -> Self? {
    let key = AppKnowledge.key(name)
    let apps = try JSONDecoder().decode(Results.self, from: bytes).results
    let exact = apps.filter { AppKnowledge.key($0.trackName) == key }
    let candidates = exact.isEmpty ? apps.filter {
      let title = AppKnowledge.key($0.trackName)
      return [":", " -", " –", " —", ",", " |"].contains { title.hasPrefix(key + $0) }
    } : exact
    return candidates.count == 1 ? candidates.first : nil
  }
  static func searchURL(_ name: String, country: String) -> URL? {
    var url = URLComponents(string: "https://itunes.apple.com/search")
    url?.queryItems = [.init(name:"term",value:name),.init(name:"entity",value:"software"),
                       .init(name:"country",value:country),.init(name:"limit",value:"6")]
    return url?.url
  }
}
