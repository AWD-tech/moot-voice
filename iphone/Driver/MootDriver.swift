import XCTest

/// An Xcode test, never linked into either phone app. No network listener.
/// Routine tests are isolated to Moot Pad. Real app operations require the manual scheme.
@MainActor final class MootDriver: XCTestCase {
  private let session = UUID()
  private var seen = Set<UUID>()
  private let pad = XCUIApplication(bundleIdentifier: "org.mootvoice.labpad")
  private let host = XCUIApplication()
  private enum Halt: Error { case changed, timeout }

  private func start() {
    continueAfterFailure = false
    host.launchArguments = ["-supervisedSession", session.uuidString]
    host.launch()
  }
  private func issue() -> LabTicket? {
    guard host.state == .runningForeground else { return nil }
    let item = host.staticTexts["ticket"]
    guard item.exists, item.isHittable, let value = item.value as? String else { return nil }
    return LabTicket.decode(value, session: session)
  }
  private func stable(_ ticket: LabTicket, _ matches: () -> Bool) throws {
    let until = Date().addingTimeInterval(4)
    var reads = 0
    while Date() < until {
      guard pad.state == .runningForeground, ticket.valid(for: session, now: Date()) else {
        throw Halt.changed
      }
      reads = matches() ? reads + 1 : 0
      if reads == 2 { return }
      Thread.sleep(forTimeInterval: 0.12)
    }
    throw Halt.timeout
  }
  private func runOnce(_ ticket: LabTicket) throws {
    guard issue() == ticket, seen.insert(ticket.nonce).inserted, pad.state == .notRunning else {
      throw Halt.changed
    }
    pad.launchArguments = ticket.action == .uncheck ? ["-startChecked"] : []
    pad.launch()
    let heading = pad.staticTexts["heading"]
    try stable(ticket) { heading.isHittable && heading.label == "Field notes" }
    switch ticket.action {
    case .device: throw Halt.changed
    case .read: break
    case .check, .uncheck:
      let control = pad.switches["reviewed"]
      let desired = ticket.action == .check ? "1" : "0"
      let before = desired == "1" ? "0" : "1"
      try stable(ticket) {
        control.isHittable && control.isEnabled && control.value as? String == before
      }
      control.tap()
      try stable(ticket) { control.isHittable && control.value as? String == desired }
    case .open:
      let control = pad.buttons["details"]
      try stable(ticket) {
        control.isHittable && control.isEnabled && !self.pad.staticTexts["detailHeading"].exists
      }
      control.tap()
      try stable(ticket) {
        self.pad.staticTexts["detailHeading"].label == "Sample details"
          && self.pad.staticTexts["detailHeading"].isHittable
      }
    case .scroll:
      let sheet = pad.scrollViews["paper"]
      let end = pad.staticTexts["end"]
      try stable(ticket) { sheet.isHittable && !end.isHittable }
      for _ in 0..<3 {
        if end.isHittable { break }
        let baseline = heading.frame
        try stable(ticket) { sheet.isHittable && heading.frame == baseline }
        sheet.swipeUp()
        try stable(ticket) { end.isHittable || heading.frame.minY < baseline.minY }
      }
      try stable(ticket) { end.isHittable && end.label == "End of notes" }
    case .insert(let text):
      let field = pad.textFields["note"]
      func blank() -> Bool {
        field.isHittable && field.isEnabled
          && ["Practice note", ""].contains(field.value as? String ?? "?")
          && !pad.staticTexts["readback"].exists
      }
      try stable(ticket, blank)
      field.tap()
      try stable(ticket) { blank() && self.pad.staticTexts["focus"].label == "Editing" }
      field.typeText(text)
      try stable(ticket) {
        field.value as? String == text && self.pad.staticTexts["readback"].label == text
      }
    }
  }
  private func operate(_ command: DeviceCommand, ticket: LabTicket) throws -> Bool {
    guard ProcessInfo.processInfo.environment["MOOT_SUPERVISED"] == "1",
      command.valid, issue() == ticket, seen.insert(ticket.nonce).inserted
    else { throw Halt.changed }
    let app = XCUIApplication(bundleIdentifier: command.app.bundle)
    app.activate()
    func safe() -> Bool {
      app.state == .runningForeground && ticket.valid(for: session, now: Date())
        && !app.alerts.firstMatch.exists && !app.sheets.firstMatch.exists
        && !app.secureTextFields.firstMatch.exists && !app.keyboards.firstMatch.exists
    }
    func wait(_ condition: () -> Bool) throws {
      let deadline = Date().addingTimeInterval(4)
      var hits = 0
      while Date() < deadline {
        guard safe() else { throw Halt.changed }
        hits = condition() ? hits + 1 : 0
        if hits == 2 && safe() { return }
        Thread.sleep(forTimeInterval: 0.12)
      }
      throw Halt.timeout
    }
    func key(_ label: String) throws {
      let target = app.buttons.matching(NSPredicate(format: "label == %@", label))
      try wait { target.count == 1 && target.element.isHittable && target.element.isEnabled }
      guard safe(), target.count == 1, target.element.label == label, target.element.isHittable
      else { throw Halt.changed }
      target.element.tap()
    }
    func number(_ expected: Int) -> Bool {
      let found = app.staticTexts.allElementsBoundByIndex.filter {
        $0.isHittable && $0.frame.midY < app.frame.height * 0.48
          && $0.label.replacingOccurrences(of: ",", with: "") == String(expected)
      }
      return found.count == 1
    }
    var ok = false
    do {
      try wait { app.windows.firstMatch.exists }
      switch command {
      case .show: break
      case .shorts, .xFeed, .instagramScroll, .likePost, .likeVideo, .inspectVideo, .finishVideo: throw Halt.changed
      case .clock(let page):
        let button = app.tabBars.buttons[page.rawValue]
        try wait { button.isHittable && button.isEnabled }
        if !button.isSelected {
          guard safe(), button.isHittable, button.label == page.rawValue else { throw Halt.changed }
          button.tap()
        }
        try wait { button.isSelected && button.isHittable }
      case .sum(let a, let b), .product(let a, let b), .quotient(let a, let b):
        guard let operation = command.arithmetic else { throw Halt.changed }
        // Never clear the owner's calculation. Require the initial clear state.
        try wait {
          number(0) && (app.buttons["All Clear"].isHittable || app.buttons["AC"].isHittable)
        }
        for (index, value) in [a, b].enumerated() {
          if index == 1 {
            try key(operation.button)
            try wait { app.buttons[operation.button].isSelected && number(a) }
          }
          var partial = 0
          for digit in String(value) {
            if partial > 0 { try wait { number(partial) } }
            try key(String(digit))
            partial = partial * 10 + (digit.wholeNumberValue ?? 0)
            try wait { number(partial) }
          }
        }
        try key("Equals")
        try wait { number(operation.result) && !app.buttons[operation.button].isSelected }
      }
      ok = true
    } catch { ok = false }
    // Leave the result visible. Never switch back over the user's intervention.
    while app.state == .runningForeground && ticket.valid(for: session, now: Date()) {
      Thread.sleep(forTimeInterval: 0.25)
    }
    guard host.wait(for: .runningForeground, timeout: 1.5), issue() == ticket else {
      throw Halt.changed
    }
    return ok
  }
  private func serve(_ offer: LabTicket) throws {
    if case .device(let command) = offer.action {
      let result = try operate(command, ticket: offer)
      try deliver(offer, verified: result)
      return
    }
    guard pad.state == .notRunning, issue() == offer, !seen.contains(offer.nonce) else {
      throw Halt.changed
    }
    var verified = false
    do {
      try runOnce(offer)
      verified = true
    } catch {}
    guard seen.contains(offer.nonce), pad.state == .runningForeground,
      offer.valid(for: session, now: Date())
    else { throw Halt.changed }
    // Only terminate the scratch instance this test launched.
    pad.terminate()
    host.activate()
    try deliver(offer, verified: verified)
  }
  private func deliver(_ offer: LabTicket, verified: Bool) throws {
    guard issue() == offer else { throw Halt.changed }
    let reply = host.textFields["receipt"]
    guard reply.isHittable else { throw Halt.changed }
    reply.tap()
    guard issue() == offer, reply.isHittable else { throw Halt.changed }
    reply.typeText(offer.nonce.uuidString + (verified ? "-ok" : "-stop"))
    guard verified else { throw Halt.changed }
  }
  private func exercise(_ name: String, reading: Bool = false) throws {
    start()
    let choose = host.buttons[name]
    for _ in 0..<3 {
      if choose.waitForExistence(timeout: 1.5) && choose.isHittable { break }
      host.swipeUp()
    }
    XCTAssertTrue(choose.isHittable)
    choose.tap()
    XCTAssertNil(issue())
    host.buttons["runOnce"].tap()
    XCTAssertTrue(host.staticTexts["ticket"].waitForExistence(timeout: 3))
    let ticket = try XCTUnwrap(issue())
    try serve(ticket)
    XCTAssertTrue(host.staticTexts["result"].waitForExistence(timeout: 4))
    XCTAssertEqual(
      host.staticTexts["result"].label,
      reading ? "Verified heading · Field notes" : "Verified in Moot Pad.")
  }
  func testRead() throws { try exercise("propose-Read the sample heading", reading: true) }
  func testCheck() throws { try exercise("propose-Check Reviewed") }
  func testUncheck() throws { try exercise("propose-Uncheck Reviewed") }
  func testOpen() throws { try exercise("propose-Open details") }
  func testScroll() throws { try exercise("propose-Scroll to the last line") }
  func testTyping() throws { try exercise("Review typing") }
  func testCancellation() throws {
    start()
    let choose = host.buttons["propose-Check Reviewed"]
    for _ in 0..<3 {
      if choose.waitForExistence(timeout: 1.5) && choose.isHittable { break }
      host.swipeUp()
    }
    XCTAssertTrue(choose.isHittable)
    choose.tap()
    host.buttons["Cancel"].tap()
    XCTAssertNil(issue())
    XCTAssertEqual(pad.state, .notRunning)
  }
  func testSupervised() throws {
    guard ProcessInfo.processInfo.environment["MOOT_SUPERVISED"] == "1" else {
      throw XCTSkip("Manual session requires the MootSupervised scheme.")
    }
    start()
    let limit = Date().addingTimeInterval(180)
    while Date() < limit && host.state == .runningForeground {
      if let offer = issue() { try serve(offer) }
      Thread.sleep(forTimeInterval: 0.25)
    }
  }
}
