import Foundation

/// Only fixed, local commands can leave an explicitly started mic session.
enum LiveCommand: Codable, Equatable, Sendable {
  case open(DeviceApp), swipe(DeviceApp), likeVisible, likeVideo(VideoTopic), pause, stop
  var target: DeviceApp? {
    switch self {
    case .open(let app): app
    case .swipe(let app): app == .x || app == .youtube || app == .instagram ? app : nil
    case .likeVisible, .likeVideo: .x
    case .pause, .stop: nil
    }
  }
  static func parse(_ text: String, current: DeviceApp?) -> Self? {
    guard !text.contains("?"), !text.contains(where: { $0.isNewline }) else { return nil }
    let words = SpokenCommand.best(text, alternatives: []).lowercased().trimmingCharacters(in: CharacterSet(charactersIn: " .!"))
    if ["stop", "stop listening", "stop moot"].contains(words) { return .stop }
    if ["pause", "pause scrolling", "stop scrolling"].contains(words) { return .pause }
    if ["scroll", "scroll down", "next", "next post", "next video"].contains(words),
        let current, current == .x || current == .youtube || current == .instagram { return .swipe(current) }
    if current == .x && ["like this post", "like this tweet", "like it", "like"].contains(words) { return .likeVisible }
    switch DeviceCommand.parse(words) {
    case .show(let app): return .open(app)
    case .instagramScroll: return .swipe(.instagram)
    case .shorts: return .swipe(.youtube)
    case .xFeed: return .swipe(.x)
    case .likeVideo(let topic): return .likeVideo(topic)
    default: return nil
    }
  }
}
