import EventKit
import UIKit

@MainActor final class PhoneActions {
  private var ticket: ShortcutTicket?
  private var run = UUID()

  func execute(
    _ action: PhoneAction, active: @escaping () -> Bool, report: @escaping (String) -> Void
  ) {
    guard active() else { return }
    ticket = nil
    let id = UUID()
    run = id
    guard action.valid else { report("Check the name and text, then try again."); return }
    switch action {
    case .reminder(let title):
      let started = Date()
      Task { @MainActor [weak self] in
        guard let self, self.run == id, active() else { return }
        let store = EKEventStore()
        do {
          let allowed = try await store.requestFullAccessToReminders()
          guard self.run == id, active() else { return }
          guard allowed, EKEventStore.authorizationStatus(for: .reminder) == .fullAccess else {
            report("Reminders access is off. Nothing was added.")
            return
          }
          guard let list = store.defaultCalendarForNewReminders(), list.allowsContentModifications else {
            report("Choose a writable default list in Reminders first.")
            return
          }
          let reminder = EKReminder(eventStore: store)
          reminder.title = title
          reminder.calendar = list
          guard active(), self.run == id else { return }
          guard (0..<45).contains(Date().timeIntervalSince(started)) else {
            report("Review expired. Ask again to add the reminder.")
            return
          }
          try store.save(reminder, commit: true)
          let identifier = reminder.calendarItemIdentifier
          let verifier = EKEventStore()
          defer { withExtendedLifetime(verifier) {} }
          guard !identifier.isEmpty,
            let saved = verifier.calendarItem(withIdentifier: identifier) as? EKReminder,
            saved.calendarItemIdentifier == identifier, saved.title == title,
            saved.calendar?.calendarIdentifier == list.calendarIdentifier
          else {
            report("Couldn’t verify the new reminder. Check Reminders before trying again.")
            return
          }
          report("Verified the new reminder in your default list.")
        } catch {
          if self.run == id && active() { report("Couldn’t confirm the save. Check Reminders.") }
        }
      }
    case .shortcut:
      #if MOOT_DEVELOPER
      let launch = ShortcutTicket(scheme: "moot-developer")
      #else
      let launch = ShortcutTicket(scheme: "moot-mobile")
      #endif
      guard let url = launch.launchURL(for: action) else { report("Check the shortcut name."); return }
      guard active(), run == id else { return }
      ticket = launch
      UIApplication.shared.open(url, options: [:]) { [weak self] opened in
        guard let self, self.ticket?.nonce == launch.nonce else { return }
        if !opened { self.ticket = nil }
        if active() {
          report(opened ? "Opened Shortcuts. The outcome is unknown." : "Couldn’t open Shortcuts.")
        }
      }
    }
  }

  func handle(_ url: URL) -> String? {
    ShortcutTicket.consume(&ticket, url: url)
  }
}
