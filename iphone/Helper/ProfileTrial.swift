import XCTest

enum ProfileTrial {
  private struct Session {
    let task: ProfileTask
    let owner: String
    let proof: UUID
    let grid: [String]
    let expires: ContinuousClock.Instant
  }
  private static var session: Session?
  private struct Entry {
    let label: String
    let frame: CGRect
  }
  static func run(_ task: ProfileTask, owner: String, proof: UUID?, authorized: () -> Bool) -> [String:JSONValue] {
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
      let heading = top.first { node in
        let name = node.label.lowercased()
        return [task.handle, "@"+task.handle, task.handle+", verified", task.handle+" verified"].contains(name)
      }
      guard let heading,
        heading.label.lowercased().contains("verified") || top.contains(where: {
          $0.label.lowercased() == "verified" && $0.frame.intersects(heading.frame.insetBy(dx: -32, dy: -8))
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
    Thread.sleep(forTimeInterval: 1.1)
    guard let first = grid() else { return result("noProfile") }
    if task.count == 0 { return result("profile") }
    if proof == nil {
      guard !first.isEmpty, active() else { return result("noGrid") }
      let id = UUID()
      moot.activate()
      guard moot.wait(for: .runningForeground, timeout: 2), authorized() else { return result("blocked") }
      session = Session(task: task, owner: owner, proof: id, grid: first.map(\.label), expires: .now + .seconds(60))
      var response = result("profileEvidence")
      response["proof"] = .string(id.uuidString)
      response["handle"] = .string(task.handle)
      return response
    }
    guard let previous, previous.grid == first.map(\.label) else { return result("changed") }
    var entries = first
    var offset = 0
    while checked < task.count && active() {
      if checked >= offset + entries.count {
        let old = entries.map(\.label)
        guard let last = old.last, active() else { break }
        app.swipeUp(velocity: .slow)
        Thread.sleep(forTimeInterval: 0.6)
        guard let next = grid(), let overlap = next.firstIndex(where: { $0.label == last }),
              overlap + 1 < next.count else { break }
        offset = checked - overlap - 1
        entries = next
      }
      let entry = entries[checked - offset]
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
