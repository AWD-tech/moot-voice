import XCTest

// Only a fresh foreground Moot request can bind a voice session. From then
// on, verify the last observed app before every action. No durable grant.
enum LiveTrial {
  private static var binding: (owner: String, token: UUID, target: DeviceApp, expires: ContinuousClock.Instant)?
  static func run(_ command: LiveCommand, owner: String, token: UUID, authorized: () -> Bool) -> String {
    guard Thread.isMainThread, let target = command.target, authorized() else { return "blocked" }
    let moot = XCUIApplication(bundleIdentifier: "org.mootvoice.mobile")
    let fromMoot = moot.state == .runningForeground
    if !fromMoot {
      guard let last = binding, last.owner == owner, last.token == token, last.expires > .now,
        XCUIApplication(bundleIdentifier: last.target.bundle).state == .runningForeground,
        authorized() else { return "feedInterrupted" }
      if case .likeVisible = command, last.target != .x { return "blocked" }
    }
    let app = XCUIApplication(bundleIdentifier: target.bundle)
    if command == .likeVisible {
      guard !fromMoot, app.state == .runningForeground else { return "blocked" }
      return SpecificLike.visible(app, authorized: authorized)
    }
    guard authorized() else { return "blocked" }
    if app.state != .runningForeground { app.activate() }
    guard app.wait(for: .runningForeground, timeout: 2), authorized() else { return "unverified" }
    binding = (owner, token, target, .now + .seconds(600))
    switch command {
    case .open: return app.state == .runningForeground ? "opened" : "unverified"
    case .likeVideo(let topic): return FeedTrial.run(app, shorts: false, count: 3, topic: topic, authorized: authorized)
    case .swipe(.instagram): return FeedTrial.instagram(app, authorized: authorized)
    case .swipe: return FeedTrial.run(app, shorts: target == .youtube, count: 1, authorized: authorized)
    default: return "blocked"
    }
  }
}
