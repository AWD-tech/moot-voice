import SwiftUI

typealias LearnedStep = LearnedBehavior<DeviceApp, DeviceCommand.Page>

extension LearnedBehavior where App == DeviceApp, Page == DeviceCommand.Page {
  var navigation: DeviceCommand? {
    switch self {
    case .show(let app): .show(app)
    case .clock(let page): .clock(page)
    case .instagramScroll: .instagramScroll
    default: nil
    }
  }
  var title: String {
    switch self {
    case .lesson(let app): "Demonstration · " + app
    case .tasks: "Show tasks"
    case .newTask: "Start a new task draft"
    case .appendNote: "Start a note addition"
    case .reply: "Open the reply editor"
    case .calendar: "Review a new calendar event"
    case .show(let app): "Open " + app.rawValue
    case .clock(let page): "Show " + page.rawValue + " in Clock"
    case .instagramScroll: "Scroll down in Instagram"
    case .swipe(let up): up ? "Swipe up · manual" : "Swipe down · manual"
    }
  }
}

struct WatchLearnBanner: View {
  @ObservedObject var model: Assistant
  var body: some View {
    if model.learning.session != nil {
      HStack {
        Label("Watching · " + String(model.learning.draft.count), systemImage: "eye.fill")
          .font(.headline)
        Spacer()
        Button("Stop & review") { model.stopWatching() }
          .buttonStyle(.borderedProminent)
      }
      .padding(.horizontal).padding(.vertical, 6).background(.regularMaterial)
    } else if model.learning.reviewing && model.selected != 3 {
      Button("Review learned steps") { model.selected = 3 }
        .buttonStyle(.bordered).padding(.vertical, 4)
    }
  }
}

struct WatchLearnSection: View {
  @ObservedObject var model: Assistant
  @ObservedObject var session: CalculatorSession
  @State private var deleting: UUID?

  var body: some View {
    Section {
      if model.learning.reviewing {
        if model.learning.draft.isEmpty {
          Text("No supported steps. Try asking Moot to open Instagram or YouTube.")
        }
        ForEach(model.learning.draft.indices, id: \.self) { index in
          let step = model.learning.draft[index]
          HStack {
            Text(String(index + 1) + ". " + step.title)
            Spacer()
            Menu {
              Button("Move up") { model.learning.moveUp(index) }.disabled(index == 0)
              Button("Remove", role: .destructive) { model.learning.remove(index) }
            } label: {
              Image(systemName: "ellipsis.circle").frame(width: 44, height: 44)
            }.accessibilityLabel("Edit step " + String(index + 1))
          }
        }
        Button("Save routine") {
          if model.learning.save() { model.save() }
        }.disabled(model.learning.draft.isEmpty || model.saveWarning)
        Button("Discard changes", role: .destructive) { model.learning.discard() }
      } else if model.learning.session != nil {
        Text("Only supported steps in Moot are being noted.")
        Button("Discard without saving", role: .destructive) { model.learning.discard() }
      } else {
        if model.learning.canStart {
          Button { model.startWatching() } label: {
            Label("Start watching", systemImage: "eye")
          }.disabled(model.busy || model.waitingForShortcut || session.running || session.pendingReview != nil)
          DemoImportButton { actions in
            model.learning.preview(actions)
          }
        } else {
          Text("Delete a routine to make room for another.")
        }
        ForEach(model.learning.saved) { routine in
          DisclosureGroup {
            ForEach(routine.steps.indices, id: \.self) { index in
              let step = routine.steps[index]
              Button { model.repeatStep(routine, at: index) } label: {
                Label(String(index + 1) + ". " + step.title,
                      systemImage: step.navigation == nil ? "arrow.right.circle" : "checkmark.shield")
              }.disabled(session.pendingReview != nil || session.running || model.busy)
            }
            Button("Edit steps") { model.learning.edit(routine.id) }
            Button("Delete routine", role: .destructive) { deleting = routine.id }
          } label: {
            VStack(alignment: .leading) {
              Text(routine.steps.first?.title ?? "Routine")
              Text("Steps · " + String(routine.steps.count)).font(.subheadline).foregroundStyle(.secondary)
            }
          }
        }
      }
      if model.saveWarning { Text("Storage unavailable. Changes may be lost.").foregroundStyle(.orange) }
    } header: {
      Text(model.learning.reviewing ? "Review learned steps" : "Watch and Learn")
    } footer: {
      if model.learning.reviewing {
        Text("Check every suggestion. Use the menu on a step to reorder or remove it. Saving runs nothing.")
      } else {
        Text("Learn up to 16 steps in Moot, including tasks, notes, reply and event drafts, and verified app or Clock requests. Watching saves no screen, audio or message text. Tap a saved step to repeat it. App Control asks again.")
      }
    }
    .confirmationDialog("Delete this routine?", isPresented: Binding(
      get: { deleting != nil }, set: { if !$0 { deleting = nil } }
    ), titleVisibility: .visible) {
      Button("Delete routine", role: .destructive) {
        if let id = deleting { model.learning.delete(id); model.save() }
        deleting = nil
      }
      Button("Cancel", role: .cancel) { deleting = nil }
    }
  }
}
