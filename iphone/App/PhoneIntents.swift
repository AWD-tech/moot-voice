import AppIntents
import Foundation

enum ShortcutInbox {
  static let key = "MootShortcutOpenUntil"
  static let opened = Notification.Name("MootShortcutOpened")
}

struct TalkToMoot: AppIntent {
  static var title: LocalizedStringResource = "Talk to Moot"
  static var description = IntentDescription("Open Moot for one spoken request.")
  static var openAppWhenRun: Bool = true
  static var authenticationPolicy: IntentAuthenticationPolicy = .requiresLocalDeviceAuthentication
  @MainActor func perform() async throws -> some IntentResult {
    UserDefaults.standard.set(Date().addingTimeInterval(10), forKey: ShortcutInbox.key)
    NotificationCenter.default.post(name: ShortcutInbox.opened, object: nil)
    return .result()
  }
}
struct MootShortcuts: AppShortcutsProvider {
  static var appShortcuts: [AppShortcut] {
    AppShortcut(
      intent: TalkToMoot(),
      phrases: ["Talk to \(.applicationName)", "Listen with \(.applicationName)"],
      shortTitle: "Start listening", systemImageName: "mic.fill")
  }
}
