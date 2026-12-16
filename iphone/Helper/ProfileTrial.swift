import XCTest

enum ProfileTrial {
  private struct Session {
    let task: ProfileTask
    let owner: String
    let proof: UUID
    let grid: [String]
    let known: [String]
    let progress: ProfileProgress
    let expires: ContinuousClock.Instant
  }
  private static var session: Session?
  private struct Entry {
    let label: String
    let frame: CGRect
  }
  static func run(_ task: ProfileTask, owner: String, proof: UUID?, authorized: () -> Bool) -> [String:JSONValue] {
    let checkpoint = ContinuousClock.now + .seconds(7)
    let previous = session
    session = nil
    let app = XCUIApplication(bundleIdentifier: DeviceApp.instagram.bundle)
    let moot = XCUIApplication(bundleIdentifier: "org.mootvoice.mobile")
    var liked = 0, checked = 0
    func result(_ status: String) -> [String:JSONValue] {
      print("Profile check: \(status) checked=\(checked) liked=\(liked)")
      return ["status":.string(status), "target":.string(DeviceApp.instagram.bundle),
        "checked":.string(String(checked)), "liked":.string(String(liked))]
    }
    func active() -> Bool { authorized() && app.state == .runningForeground }
    guard authorized(), task.valid, moot.state == .runningForeground,
      #available(iOS 16.4, *), let link = task.link else { return result("blocked") }
    if let proof {
      guard let previous, previous.owner == owner, previous.proof == proof, previous.expires > .now,
            previous.task == task, task.count > 0 else { return result("expired") }
      checked = previous.progress.checked
      liked = previous.progress.liked
      app.activate()
    } else {
      app.open(link)
    }
    guard app.wait(for: .runningForeground, timeout: 3) else { return result("notOpen") }

    func snapshot() -> (CGRect, [XCUIElementSnapshot])? {
      guard active(), let root = try? app.snapshot(), !root.frame.isEmpty,
        !XCUIApplication(bundleIdentifier: "com.apple.springboard").alerts.firstMatch.exists else { return nil }
      var stack = [root], nodes = [XCUIElementSnapshot]()
      while let node = stack.popLast() {
        stack += node.children
        guard node.frame.intersects(root.frame), !node.frame.isEmpty else { continue }
        if [.alert,.menu,.popover,.secureTextField,.keyboard,.sheet,.webView].contains(node.elementType) { return nil }
        nodes.append(node)
      }
      return active() ? (root.frame, nodes) : nil
    }
    func grid() -> [Entry]? {
      guard let (frame, nodes) = snapshot() else { return nil }
      let top = nodes.filter { $0.frame.midY < frame.minY + 0.22 * frame.height }
      guard top.contains(where: { heading in
        let badge = top.contains { node in
          node.label.lowercased() == "verified" && node.frame != heading.frame &&
            node.frame.intersects(heading.frame.insetBy(dx: -32, dy: -8))
        }
        return task.matchesHeader(heading.label, adjacentBadge: badge)
      }) else { return nil }
      var cells = [Entry]()
      for node in nodes {
        guard node.elementType == .button, node.isEnabled, frame.contains(node.frame) else { continue }
        let width: CGFloat = node.frame.width / frame.width
        guard width > 0.28, width < 0.36, node.frame.height > node.frame.width * 0.85 else { continue }
        let title = node.label.lowercased()
        guard ["photo", "video", "reel", "carousel"].contains(where: { title.hasPrefix($0) }) else { continue }
        cells.append(Entry(label: node.label, frame: node.frame))
      }
      cells.sort { a, b in
        if a.frame.minY == b.frame.minY { return a.frame.minX < b.frame.minX }
        return a.frame.minY < b.frame.minY
      }
      guard Set(cells.map(\.label)).count == cells.count else { return nil }
      return cells
    }
    func checkpointResult(_ labels: [String], known: [String]) -> [String:JSONValue] {
      guard active(), !labels.isEmpty, grid()?.map(\.label) == labels, active() else { return result("changed") }
      let id = UUID()
      moot.activate()
      guard moot.wait(for: .runningForeground, timeout: 2), authorized() else { return result("blocked") }
      session = Session(task: task, owner: owner, proof: id, grid: labels, known: known,
        progress: ProfileProgress(checked: checked, liked: liked),
        expires: .now + .seconds(checked == 0 ? 60 : 8))
      var response = result(checked == 0 ? "profileEvidence" : "checkpoint")
      response["proof"] = .string(id.uuidString)
      response["handle"] = .string(task.handle)
      return response
    }
    // Allow a slow profile deep link to settle. Never act on a partially loaded grid.
    var first: [Entry]?
    for _ in 0..<6 {
      guard active() else { return result("blocked") }
      Thread.sleep(forTimeInterval: 0.35)
      first = grid()
      if let first, !first.isEmpty || task.count == 0 { break }
    }
    guard let first else { return result("noProfile") }
    if task.count == 0 { return result("profile") }
    let labels = first.map(\.label)
    if proof == nil {
      guard !labels.isEmpty else { return result("noGrid") }
      return checkpointResult(labels, known: [])
    }
    guard let previous, !labels.isEmpty, previous.grid == labels, previous.known.count == checked,
          previous.expires > .now else { return result("changed") }
    var entries = first
    var known = previous.known
    var offset = checked == 0 ? 0 : known.firstIndex(of: labels[0]) ?? -1
    guard offset >= 0, checked >= offset, checked - offset <= labels.count,
          known.dropFirst(offset).elementsEqual(labels.prefix(checked - offset)) else { return result("changed") }
    while checked < task.count && active() {
      if checked > previous.progress.checked && ContinuousClock.now >= checkpoint {
        return checkpointResult(entries.map(\.label), known: known)
      }
      if checked == offset + entries.count {
        guard grid()?.map(\.label) == entries.map(\.label), active() else { break }
        // Move one row, preserving a visible row for the overlap check.
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.78))
        let end = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.48))
        guard active() else { break }
        start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.15)
        Thread.sleep(forTimeInterval: 0.5)
        guard let next = grid(), let nextOffset = ProfileProgress.offset(known: known, page: next.map(\.label)) else { break }
        offset = nextOffset
        entries = next
      }
      guard entries.indices.contains(checked - offset) else { break }
      let entry = entries[checked - offset]
      guard !known.contains(entry.label) else { break }
      let tile = app.buttons.matching(NSPredicate(format: "label == %@", entry.label))
      guard tile.count == 1, tile.element.isHittable, tile.element.frame == entry.frame,
        grid()?.map(\.label) == entries.map(\.label), active() else { break }
      tile.element.tap()
      Thread.sleep(forTimeInterval: 0.35)
      func heart() -> XCUIElementSnapshot? {
        guard let (frame, nodes) = snapshot() else { return nil }
        let cells = nodes.filter { n in
          n.elementType == .cell && n.children.contains(where: { $0.label.lowercased() == task.handle }) &&
            n.children.contains(where: { $0.label == entry.label })
        }
        guard cells.count == 1 else { return nil }
        let controls = cells[0].children.filter { $0.elementType == .button && $0.isEnabled &&
          frame.contains($0.frame) && ["Like","Unlike"].contains($0.label) }
        return controls.count == 1 ? controls.first : nil
      }
      guard let button = heart() else { break }
      if button.label == "Like" && !button.isSelected {
        let hits = app.buttons.matching(NSPredicate(format: "label == 'Like' AND selected == NO"))
          .allElementsBoundByIndex.filter { $0.frame == button.frame }
        guard hits.count == 1, hits[0].isHittable, let fresh = heart(), fresh.label == "Like",
          fresh.frame == button.frame, !fresh.isSelected, active() else { break }
        hits[0].tap()
        Thread.sleep(forTimeInterval: 0.3)
        guard heart()?.label == "Unlike" else { return result("uncertain") }
        liked += 1
      } else if button.label != "Unlike" { break }
      known.append(entry.label)
      checked += 1
      if checked == task.count { return result("finished") }
      let back = app.navigationBars.buttons["Back"]
      guard back.exists, back.isHittable, active() else { break }
      back.tap()
      Thread.sleep(forTimeInterval: 0.25)
    }
    return result("stopped")
  }
}
