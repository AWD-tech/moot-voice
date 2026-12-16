import XCTest

// Only the dedicated development runner links this. Never accept coordinates,
// a URL, a remote app name or text to type. Return a status, never screen content.
enum CalculatorTrial {
  static func run(_ params: [String: JSONValue]?) -> [String: JSONValue] {
    func receipt(_ status: String) -> [String: JSONValue] { ["status": .string(status)] }
    guard Thread.isMainThread, let token = params?["operation"]?.stringValue, token.utf8.count < 512,
      let data = Data(base64Encoded: token),
      let command = try? JSONDecoder().decode(DeviceCommand.self, from: data),
      command.app == .calculator, command.valid,
      let sent = Double(params?["sent"]?.stringValue ?? ""),
      (0..<4).contains(Date().timeIntervalSince1970 - sent),
      !LockStateMonitor.shared().isLocked,
      XCUIApplication(bundleIdentifier: "org.mootvoice.mobile").state == .runningForeground
    else { return receipt("blocked") }
    let deadline = Date().addingTimeInterval(17)
    let app = XCUIApplication(bundleIdentifier: command.app.bundle)
    app.activate()
    guard app.wait(for: .runningForeground, timeout: 3) else { return receipt("unverified") }
    func safe() -> Bool {
      Date() < deadline && !LockStateMonitor.shared().isLocked && app.state == .runningForeground
        && !app.alerts.firstMatch.exists && !app.sheets.firstMatch.exists
        && !app.keyboards.firstMatch.exists && app.windows.firstMatch.exists
    }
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
    guard settled({ app.windows.firstMatch.exists }) else { return receipt("unverified") }
    if command == .show(.calculator) { return receipt("opened") }
    guard let math = command.arithmetic else { return receipt("blocked") }
    func number(_ expected: Int) -> Bool {
      app.staticTexts.allElementsBoundByIndex.filter {
        $0.frame.midY < app.frame.height * 0.48 && $0.isHittable
          && $0.label.replacingOccurrences(of: ",", with: "") == String(expected)
      }.count == 1
    }
    func key(_ name: String) -> Bool {
      let buttons = app.buttons.matching(NSPredicate(format: "label == %@", name))
      guard buttons.count == 1, buttons.element.isEnabled, buttons.element.isHittable, safe(),
        buttons.count == 1, buttons.element.label == name else { return false }
      buttons.element.tap()
      return true
    }
    guard number(0), app.buttons["All Clear"].isHittable || app.buttons["AC"].isHittable
    else { return receipt("notClear") }
    switch command {
    case .sum(let a, let b), .product(let a, let b), .quotient(let a, let b):
      for (index, value) in [a,b].enumerated() {
        if index == 1 {
          guard number(a), key(math.button),
            settled({ app.buttons[math.button].isSelected && number(a) })
          else { return receipt("operator") }
        }
        var partial = 0
        for digit in String(value) {
          guard (partial == 0 || number(partial)), key(String(digit)) else { return receipt("digit") }
          partial = partial * 10 + (digit.wholeNumberValue ?? 0)
          guard settled({ number(partial) }) else { return receipt("display") }
        }
      }
      guard number(b), key("Equals"),
        settled({ number(math.result) && !app.buttons[math.button].isSelected })
      else { return receipt("equals") }
      return receipt("calculated")
    default: return receipt("blocked")
    }
  }
}
