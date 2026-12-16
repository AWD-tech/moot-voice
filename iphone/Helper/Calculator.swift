import XCTest
import Vision

// Gesture teaching uses a separate, authenticated request and a short-lived preview.
enum CalculatorTrial {
  // One use, same helper session, same post. No caption, URL or token in logs.
  private static var candidate: (owner: String, id: UUID, topic: VideoTopic, identity: String, until: ContinuousClock.Instant)?

  static func run(_ params: [String: JSONValue]?) -> [String: JSONValue] {
    var target = ""
    func receipt(_ status: String) -> [String: JSONValue] {
      // Record only the outcome. Never log a screen, operation, token or app content.
      print("Moot action status: " + status)
      return ["status": .string(status), "target": .string(target)]
    }
    guard Thread.isMainThread, let token = params?["operation"]?.stringValue, token.utf8.count < (params?["gesture"]?.stringValue == "v1" ? 18000 : 512),
      let data = Data(base64Encoded: token),
      let sessionID = params?["__mootSessionID"]?.stringValue,
      let expires = Double(params?["__mootExpiresAt"]?.stringValue ?? ""), expires.isFinite,
      let sent = Double(params?["sent"]?.stringValue ?? ""),
      (0..<4).contains(Date().timeIntervalSince1970 - sent),
      !LockStateMonitor.shared().isLocked
    else { return receipt("blocked") }
    let deadline = ContinuousClock.now + .seconds(17)
    func authorized() -> Bool {
      let now = Date()
      return ContinuousClock.now < deadline && now.timeIntervalSince1970 < expires
        && !LockStateMonitor.shared().isLocked
        && AuthManager.shared.activeSessions.contains {
          $0.id == sessionID && $0.grantedAt <= now && !$0.isExpired
        }
    }
    guard authorized() else { return receipt("blocked") }
    if params?["gesture"]?.stringValue == "v1" {
      guard let operation = try? JSONDecoder().decode(GestureOperation.self,from:data),
        let key = AuthManager.shared.activeSessions.first(where: { $0.id == sessionID })?.key else {return receipt("blocked")}
      let result = GestureTrial.run(operation,owner:sessionID,key:key,authorized:authorized)
      guard authorized(),let encoded = try? JSONEncoder().encode(result) else {return receipt("blocked")}
      print("Moot gesture status: " + result.status)
      return ["gesture":.string(encoded.base64EncodedString())]
    }
    if params?["profile"]?.stringValue == "check" {
      guard let task = try? JSONDecoder().decode(ProfileTask.self, from: data) else { return receipt("blocked") }
      let proof = params?["proof"]?.stringValue.flatMap(UUID.init(uuidString:))
      return ProfileTrial.run(task, owner: sessionID, proof: proof, visible: params?["visibleProfile"]?.stringValue, authorized: authorized)
    }
    if let live = params?["live"]?.stringValue {
      guard let id = UUID(uuidString: live),
        let operation = try? JSONDecoder().decode(LiveCommand.self, from: data),
        let destination = operation.target else { return receipt("blocked") }
      target = destination.bundle
      return receipt(LiveTrial.run(operation, owner: sessionID, token: id, authorized: authorized))
    }
    guard let command = try? JSONDecoder().decode(DeviceCommand.self, from: data),
      command.valid, XCUIApplication(bundleIdentifier: "org.mootvoice.mobile").state == .runningForeground,
      authorized() else { return receipt("blocked") }
    let previous = candidate
    candidate = nil
    target = command.app.bundle
    let app = XCUIApplication(bundleIdentifier: command.app.bundle)
    app.activate()
    guard app.wait(for: .runningForeground, timeout: 3) else { return receipt("unverified") }
    switch command {
    case .instagramScroll:
      return receipt(FeedTrial.instagram(app, authorized: authorized))
    case .shorts(let count), .xFeed(let count):
      return receipt(FeedTrial.run(app, shorts: command.app == .youtube, count: count, authorized: authorized))
    case .inspectVideo(let topic):
      var found: (String, String)?
      let status = FeedTrial.run(app, shorts: false, count: 3, topic: topic,
        inspect: { found = ($0, $1) }, authorized: authorized)
      guard status == "candidate", let (identity, caption) = found, authorized(),
        app.state == .runningForeground else { return receipt(status) }
      let id = UUID()
      let moot = XCUIApplication(bundleIdentifier: "org.mootvoice.mobile")
      moot.activate()
      guard moot.wait(for: .runningForeground, timeout: 2), authorized() else { return receipt("blocked") }
      candidate = (sessionID, id, topic, identity, .now + .seconds(90))
      var result = receipt(status)
      result["candidate"] = .string(id.uuidString)
      result["caption"] = .string(String(caption.prefix(280)))
      return result
    case .finishVideo(let topic, let id):
      guard let old = previous, old.owner == sessionID, old.topic == topic, old.id == id,
            old.until > .now, authorized() else { return receipt("postUnverified") }
      return receipt(SpecificLike.video(app, topic: topic, expected: old.identity,
        authorized: { authorized() && old.until > .now }) ?? "postUnverified")
    case .likeVideo(let topic):
      return receipt(FeedTrial.run(app, shorts: false, count: 3, topic: topic, authorized: authorized))
    case .likePost(let post):
      return receipt(SpecificLike.run(app, post: post, authorized: authorized))
    default: break
    }
    // An open-only request is complete when the named app remains in
    // front. Do not traverse messages or other private content just to
    // report foreground state. No further input is authorized here.
    if case .show = command {
      Thread.sleep(forTimeInterval: 0.25)
      guard authorized(), app.state == .runningForeground else { return receipt("unverified") }
      return receipt("opened")
    }
    // Resolve guards against the same accessibility snapshot. Re-querying each
    // descendant individually was slow enough for the task allowance to expire.
    func safeSnapshot() -> [XCUIElementSnapshot]? {
      guard authorized(), app.state == .runningForeground,
        let root = try? app.snapshot() else { return nil }
      var stack = [root]
      var controls: [XCUIElementSnapshot] = []
      var window = false
      while let node = stack.popLast() {
        switch node.elementType {
        case .alert, .sheet, .keyboard, .secureTextField, .popover, .menu: return nil
        case .window: window = true
        case .staticText, .button, .key, .other: controls.append(node)
        default: break
        }
        stack.append(contentsOf: node.children)
      }
      return window && authorized() && app.state == .runningForeground ? controls : nil
    }
    func safe() -> Bool { safeSnapshot() != nil }
    func settled(_ matches: () -> Bool) -> Bool {
      let until = Date().addingTimeInterval(2.5)
      var hits = 0
      while Date() < until && safe() {
        hits = matches() ? hits + 1 : 0
        if hits >= 2 { return safe() }
        Thread.sleep(forTimeInterval: 0.09)
      }
      return false
    }
    guard settled({ true }) else { return receipt("unverified") }
    if case .clock(let page) = command {
      let tabs = app.tabBars.buttons.matching(NSPredicate(format: "label == %@", page.rawValue))
      func ready() -> Bool {
        tabs.count == 1 && tabs.element.isHittable && tabs.element.isEnabled
          && tabs.element.label == page.rawValue
      }
      guard settled(ready) else { return receipt("unverified") }
      if !tabs.element.isSelected {
        guard ready(), safe(), authorized(), app.state == .runningForeground else { return receipt("blocked") }
        tabs.element.tap()
      }
      return receipt(settled({ ready() && tabs.element.isSelected }) ? "navigated" : "unverified")
    }
    guard let math = command.arithmetic else { return receipt("blocked") }
    // Calculator exposes the expression under the value of “Edit field”
    // on some OS versions, and as text labels on others. Accept exact whole
    // expressions only, never a number that happens to occur in the keypad.
    let symbols = ["Add": "+", "Multiply": "×", "Divide": "÷", "Equals": "="]
    guard let op = symbols[math.button] else { return receipt("blocked") }
    func display(_ expected: String) -> Bool {
      guard let snapshot = safeSnapshot() else { return false }
      let window = app.frame
      let fields = snapshot.filter {
        $0.elementType == .staticText && $0.frame.midY < window.minY + window.height * 0.40 && !$0.frame.isEmpty
      }
      let values = fields.sorted { $0.frame.midY < $1.frame.midY }.map { field -> String in
        let value = field.value as? String ?? ""
        return value.isEmpty ? field.label : value
      }
      if CalculatorReadback.matches(values, expected: expected) { return true }
      if values.contains(where: { $0.contains(where: { $0.isNumber }) }) { return false }
      // Read just the display locally if UIKit exposes only a generic label.
      // No images or field contents leave the process.
      guard safe(), let image = app.screenshot().image.cgImage else { return false }
      let request = VNRecognizeTextRequest()
      request.recognitionLevel = .accurate
      request.usesLanguageCorrection = false
      request.recognitionLanguages = ["en-US"]
      request.regionOfInterest = CGRect(x: 0.02, y: 0.615, width: 0.96, height: 0.24)
      do { try VNImageRequestHandler(cgImage: image, options: [:]).perform([request]) }
      catch { return false }
      let lines = (request.results ?? []).sorted { $0.boundingBox.midY > $1.boundingBox.midY }
        .compactMap { $0.topCandidates(1).first?.string }
      return CalculatorReadback.matches(lines, expected: expected)
    }
    // The native iOS keypad uses AX keys. XCTest may report them as
    // non-hittable even on screen. Only use the measured center of a
    // unique key in a complete, unobscured keypad, never a hardcoded grid.
    struct KeyTarget: Equatable {
      let frame: CGRect
      let screen: CGRect
      let label: String
      let identifier: String
      let role: XCUIElement.ElementType
    }

    func locate(_ name: String) -> KeyTarget? {
      guard let nodes = safeSnapshot() else { return nil }
      let screen = app.frame
      let keypad = nodes.filter { node in
        let rect = node.frame
        return (node.elementType == .key || node.elementType == .button)
          && node.isEnabled && !rect.isEmpty && screen.contains(rect)
          && rect.width < screen.width * 0.48 && rect.height < screen.height * 0.24
          && rect.midY > screen.minY + screen.height * 0.40
      }
      func matches(_ key: String) -> [XCUIElementSnapshot] {
        keypad.filter { CalculatorReadback.isKey(key, label: $0.label, identifier: $0.identifier) }
      }
      let candidates = matches(name)
      guard candidates.count == 1, let node = candidates.first else {
        print("Moot keypad: target absent or ambiguous")
        return nil
      }
      let center = CGPoint(x: node.frame.midX, y: node.frame.midY)
      guard (0...9).allSatisfy({ matches(String($0)).count == 1 }),
        keypad.filter({ $0.frame.contains(center) }).count == 1 else {
        print("Moot keypad: incomplete or covered")
        return nil
      }
      return KeyTarget(frame: node.frame, screen: screen, label: node.label,
        identifier: node.identifier, role: node.elementType)
    }
    let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    func key(_ name: String, before: String) -> Bool {
      guard let target = locate(name), display(before),
        !springboard.alerts.firstMatch.exists, locate(name) == target,
        authorized(), app.state == .runningForeground else { return false }
      let point = CGVector(dx: (target.frame.midX - target.screen.minX) / target.screen.width,
        dy: (target.frame.midY - target.screen.minY) / target.screen.height)
      app.coordinate(withNormalizedOffset: point).tap()
      return true
    }
    // Never tap Clear or infer readiness from its localized name. Require
    // the entire display to be an isolated zero twice, then again at tap time.
    guard settled({ display("0") }) else { return receipt("notClear") }
    switch command {
    case .sum(let a, let b), .product(let a, let b), .quotient(let a, let b):
      var expression = ""
      for (index, value) in [a, b].enumerated() {
        if index == 1 {
          guard key(math.button, before: expression) else { return receipt("operatorKey") }
          expression += op
          guard settled({ display(expression) }) else { return receipt("operator") }
        }
        for digit in String(value) {
          guard key(String(digit), before: expression.isEmpty ? "0" : expression) else { return receipt("digit") }
          expression.append(digit)
          guard settled({ display(expression) }) else { return receipt("display") }
        }
      }
      guard key("Equals", before: expression),
        settled({ display(String(math.result)) }) else { return receipt("equals") }
      return receipt("calculated")
    default: return receipt("blocked")
    }
  }
}
