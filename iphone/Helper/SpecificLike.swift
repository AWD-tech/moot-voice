import XCTest

enum SpecificLike {
  private struct Target: Equatable {
    let cell: String
    let frame: CGRect
    let selected: Bool
  }

  // Match the visible caption, player and heart in the same native cell.
  // Re-resolve the cell before and after tapping. Never toggle twice.
  static func video(_ app: XCUIApplication, topic: VideoTopic?,
    inspect: ((String, String) -> Void)? = nil, expected: String? = nil, authorized: () -> Bool) -> String? {
    func active() -> Bool {
      authorized() && app.state == .runningForeground
    }
    struct Card: Equatable {
      let caption: String
      let identity: String
      let frame: CGRect
      let selected: Bool
    }
    func cards() -> [Card]? {
      guard active(), let root = try? app.snapshot(), active() else { return nil }
      var stack = [root], hits = [Card]()
      while let node = stack.popLast() {
        guard node.frame.intersects(root.frame) else { continue }
        if [.alert,.keyboard,.sheet,.secureTextField,.webView,.menu,.popover].contains(node.elementType) { return nil }
        stack.append(contentsOf: node.children)
        guard node.elementType == .cell else { continue }
        let labels = node.children.filter { $0.elementType == .staticText && root.frame.contains($0.frame) }.map(\.label)
        let caption = ([node.label] + labels).joined(separator: " ")
        let video = node.children.contains {
          let name = $0.label.lowercased()
          return $0.frame.intersects(root.frame) &&
            (name == "video player" || ($0.elementType == .button && ["play video", "pause video"].contains(name)))
        }
        guard video, topic?.matches(caption: caption, video: video) ?? true,
          !node.children.contains(where: { $0.elementType == .cell }) else { continue }
        let hearts = node.children.filter { $0.elementType == .button && ["Like","Unlike"].contains($0.label) }
        guard hearts.count == 1, let b = hearts.first, b.isEnabled,
              b.isSelected == (b.label == "Unlike"), !b.frame.isEmpty,
              node.frame.contains(b.frame), root.frame.contains(b.frame) else { continue }
        let identity = [node.identifier, caption].joined(separator: "\n")
        hits.append(Card(caption: caption, identity: identity, frame: b.frame, selected: b.isSelected))
      }
      return hits.sorted { $0.frame.minY < $1.frame.minY }
    }
    guard let first = cards() else { return "feedInterrupted" }
    guard let match = first.first(where: { !$0.selected }) else { return nil }
    guard first.filter({ $0.identity == match.identity }).count == 1 else { return "postUnverified" }
    if let inspect {
      guard active(), cards()?.contains(match) == true else { return "feedInterrupted" }
      inspect(match.identity, match.caption)
      return "candidate"
    }
    if let expected, expected != match.identity { return "postUnverified" }
    let buttons = app.buttons.matching(NSPredicate(format: "label == 'Like' AND selected == NO AND enabled == YES"))
      .allElementsBoundByIndex.filter { $0.frame == match.frame }
    guard buttons.count == 1, let button = buttons.first, button.isHittable,
          !XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists,
          cards()?.first(where: { !$0.selected }) == match, button.frame == match.frame, active()
    else { return "postUnverified" }
    button.tap()
    for _ in 0..<5 {
      Thread.sleep(forTimeInterval: 0.2)
      guard let now = cards() else { break }
      if now.contains(where: { $0.identity == match.identity && $0.selected }) { return "liked" }
    }
    return "likeUnverified"
  }

  static func visible(_ app: XCUIApplication, authorized: () -> Bool) -> String {
    guard authorized(), app.state == .runningForeground, let root = try? app.snapshot() else { return "postUnverified" }
    var stack = [root], posts = [SpecificPost]()
    while let node = stack.popLast() {
      if node.elementType == .cell, root.frame.intersects(node.frame),
         let post = SpecificPost.parse(node.identifier) { posts.append(post) }
      stack.append(contentsOf: node.children)
    }
    guard posts.count == 1, let post = posts.first else { return "postUnverified" }
    return run(app, post: post, open: false, authorized: authorized)
  }

  static func run(_ app: XCUIApplication, post: SpecificPost, open: Bool = true, authorized: () -> Bool) -> String {
    guard #available(iOS 16.4, *), Thread.isMainThread, let url = post.url, authorized()
    else { return "postUnverified" }
    let x = XCUIApplication(bundleIdentifier: DeviceApp.x.bundle)
    let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    func active() -> Bool {
      authorized() && app.state == .runningForeground && x.state == .runningForeground
    }
    guard active() else { return "postUnverified" }
    if open { app.open(url) }

    // Never infer the target from the deep link alone, screen position,
    // a post's text or an arbitrary link in a reply. Require the native
    // container itself to identify the post and own both direct children.
    func target() -> Target? {
      guard active(), let root = try? app.snapshot() else { return nil }
      var nodes = [root]
      var cells: [XCUIElementSnapshot] = []
      var bars = 0
      while let node = nodes.popLast() {
        switch node.elementType {
        case .alert, .sheet, .popover, .keyboard, .menu, .secureTextField, .webView:
          return nil
        case .navigationBar:
          guard node.identifier == "Post" || node.label == "Post",
            !node.frame.isEmpty, root.frame.intersects(node.frame) else { return nil }
          bars += 1
        case .cell:
          if node.identifier == post.id || node.identifier.utf8.elementsEqual(url.absoluteString.utf8) {
            cells.append(node)
          }
        default: break
        }
        nodes.append(contentsOf: node.children)
      }
      guard bars == 1, cells.count == 1, let cell = cells.first else { return nil }
      let authors = cell.children.filter {
        ($0.elementType == .staticText || $0.elementType == .button)
          && $0.label.utf8.allSatisfy({ $0 < 128 }) && $0.label.lowercased() == "@" + post.author.lowercased()
      }
      let buttons = cell.children.filter {
        $0.elementType == .button && ($0.label == "Like" || $0.label == "Unlike")
      }
      guard authors.count == 1, let author = authors.first, !author.frame.isEmpty,
        root.frame.contains(author.frame), cell.frame.contains(author.frame),
        buttons.count == 1, let button = buttons.first, button.isEnabled,
        !button.frame.isEmpty, root.frame.contains(button.frame), cell.frame.contains(button.frame),
        button.isSelected == (button.label == "Unlike"), active() else { return nil }
      return Target(cell: cell.identifier, frame: button.frame, selected: button.isSelected)
    }

    func settled(selected: Bool? = nil) -> Target? {
      let deadline = ContinuousClock.now + .seconds(3)
      var previous: Target?
      while ContinuousClock.now < deadline && active() {
        let current = target()
        if let current, current == previous, selected == nil || selected == current.selected {
          return current
        }
        previous = current
        Thread.sleep(forTimeInterval: 0.15)
      }
      return nil
    }

    guard let before = settled() else { return "postUnverified" }
    if before.selected { return "alreadyLiked" }

    // Keep identity and unselected state in the live tap query as well.
    // A late transition to Unlike must never turn into a second toggle.
    let cells = app.cells.matching(NSPredicate(format: "identifier == %@", before.cell))
    let buttons = cells.element.children(matching: .button).matching(
      NSPredicate(format: "label == 'Like' AND selected == NO AND enabled == YES"))
    guard cells.count == 1, buttons.count == 1, buttons.element.isHittable,
      buttons.element.frame == before.frame, !springboard.alerts.firstMatch.exists,
      target() == before, active() else { return "postUnverified" }
    buttons.element.tap()
    // After the sole tap, an uncertain result is never a reason to retry.
    return settled(selected: true) != nil ? "liked" : "likeUnverified"
  }
}
