import MessageUI
import SwiftUI

struct ControlView: View {
  @ObservedObject var model: Assistant
  @State private var phrase = ""
  @State private var shortcut = ""
  @State private var showBinding = false

  var body: some View {
    NavigationStack {
      List {
        NavigationLink {
          SystemAccessGuide()
        } label: {
          Label("Hands-free access", systemImage: "accessibility")
        }
        Section {
          Button {
            model.talk()
          } label: {
            Label("Speak a request", systemImage: "mic.fill").font(.headline)
          }
          ForEach(
            [
              "Walking directions to Union Station", "Search Apple Music for Debussy",
              "Draft message I’m on my way", "Draft event Team lunch",
              "Remind me to bring my charger", "Search the App Store for GarageBand",
              "Calculate 23 plus 19", "Open Calculator", "Open example.org", "Open Shortcuts",
            ], id: \.self
          ) { sample in
            Button {
              model.selected = 0
              model.input = sample
            } label: {
              HStack {
                Text(sample).foregroundStyle(.primary)
                Spacer()
                Image(systemName: "arrow.up.left").foregroundStyle(.secondary)
              }
            }.accessibilityHint("Copy to Talk for editing")
          }
        } header: {
          Text("Try a request")
        } footer: {
          Text("Tap an example to edit it in Talk. Moot asks before handing it to another app.")
        }
        Section {
          Button("Browse Wikipedia") { model.send("Open Wikipedia") }
          Text(
            "Say “Browse” and a website name, such as “Browse example dot org”. In the web view, try “Show links”, “Tap English”, “Scroll down” or “Go back”."
          )
        } header: {
          Text("Web controls")
        }
        Section {
          Text(
            "Turn on Voice Control in Settings → Accessibility. Then speak directly to your iPhone."
          )
          Text("“Open Clock” → “Tap Stopwatch”")
          Text("“Show numbers” → “Tap” and the number")
          Text("“Show grid” for an unlabeled target")
          Text("Apple Voice Control handles taps outside Moot. Moot cannot see or verify them.")
            .foregroundStyle(.secondary).font(.footnote)
        } header: {
          Text("Other iPhone apps")
        }
        Section {
          ForEach(model.bindings) { binding in
            Button {
              model.send(binding.phrase)
            } label: {
              VStack(alignment: .leading) {
                Text(binding.phrase).foregroundStyle(.primary)
                Text(binding.name).foregroundStyle(.secondary).font(.subheadline)
              }
            }
          }.onDelete { model.removeBindings($0) }
          Button {
            showBinding = true
          } label: {
            Label("Add voice command", systemImage: "plus")
          }
        } header: {
          Text("My shortcuts")
        } footer: {
          Text(
            "Connect a phrase to an existing Apple shortcut. A shortcut can open an app or run several steps. Review the shortcut in Shortcuts first."
          )
        }
        Section {
          Text(
            "Clock tabs, Calculator keys and app switching require a supervised Xcode session. Moot cannot freely tap other apps when running alone."
          )
          .font(.footnote).foregroundStyle(.secondary)
        } header: {
          Text("Supervised controls")
        }
      }.navigationTitle("Phone")
        .sheet(isPresented: $showBinding) {
          NavigationStack {
            Form {
              Section("When I say") { TextField("Start my commute", text: $phrase) }
              Section("Run my shortcut named") {
                TextField("Morning route", text: $shortcut).autocorrectionDisabled()
              }
              Text(
                "Each run needs a new confirmation. Your shortcut may share data or change settings."
              )
              if model.bindings.contains(where: { $0.phrase == ShortcutBinding.normalize(phrase) })
              {
                Text("That phrase is already in use.")
              }
            }.navigationTitle("Voice command").navigationBarTitleDisplayMode(.inline)
              .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                  Button("Cancel") { showBinding = false }
                }
                ToolbarItem(placement: .confirmationAction) {
                  Button("Save") {
                    if model.addBinding(phrase: phrase, name: shortcut) {
                      phrase = ""
                      shortcut = ""
                      showBinding = false
                    }
                  }.disabled(!model.canAdd(phrase: phrase, name: shortcut))
                }
              }
          }
        }
    }
  }
}

struct MessageDraft: UIViewControllerRepresentable {
  let bodyText: String
  let done: (String) -> Void
  final class Delegate: NSObject, MFMessageComposeViewControllerDelegate {
    let done: (String) -> Void
    init(_ callback: @escaping (String) -> Void) { done = callback }
    func messageComposeViewController(
      _ controller: MFMessageComposeViewController, didFinishWith result: MessageComposeResult
    ) {
      done(
        result == .sent
          ? "Messages reported a send. Delivery is unknown."
          : result == .cancelled ? "Message cancelled." : "Messages could not send this draft.")
    }
  }
  func makeCoordinator() -> Delegate { Delegate(done) }
  func makeUIViewController(context: Context) -> MFMessageComposeViewController {
    let editor = MFMessageComposeViewController()
    editor.messageComposeDelegate = context.coordinator
    editor.body = bodyText
    return editor
  }
  func updateUIViewController(_ controller: MFMessageComposeViewController, context: Context) {}
}

struct EmailDraft: UIViewControllerRepresentable {
  let bodyText: String
  let done: (String) -> Void
  final class Delegate: NSObject, MFMailComposeViewControllerDelegate {
    let done: (String) -> Void
    init(_ callback: @escaping (String) -> Void) { done = callback }
    func mailComposeController(
      _ controller: MFMailComposeViewController, didFinishWith result: MFMailComposeResult,
      error: Error?
    ) {
      if error != nil {
        done("Mail reported an error.")
        return
      }
      switch result {
      case .sent: done("Mail queued your email. Delivery is unknown.")
      case .saved: done("Mail reported a saved draft.")
      case .cancelled: done("Email cancelled.")
      default: done("Mail could not send this draft.")
      }
    }
  }
  func makeCoordinator() -> Delegate { Delegate(done) }
  func makeUIViewController(context: Context) -> MFMailComposeViewController {
    let editor = MFMailComposeViewController()
    editor.mailComposeDelegate = context.coordinator
    editor.setMessageBody(bodyText, isHTML: false)
    return editor
  }
  func updateUIViewController(_ controller: MFMailComposeViewController, context: Context) {}
}

/// Separate recording and nonce for each review. A command cannot approve itself.
struct SpeakDecision: View {
  @ObservedObject var model: Assistant
  let item: Approval
  @StateObject private var voice = Voice()
  @State private var feedback = ""
  @Environment(\.scenePhase) private var phase
  var body: some View {
    VStack(spacing: 6) {
      Button {
        if voice.listening { voice.finish() } else { listen() }
      } label: {
        Label(
          voice.listening ? "Say “Run once” or “Cancel”" : "Speak confirmation",
          systemImage: voice.listening ? "waveform" : "mic")
      }.frame(minHeight: 44)
      if !feedback.isEmpty || !voice.status.isEmpty {
        Text(voice.status.isEmpty ? feedback : voice.status).font(.footnote)
      }
    }.onChange(of: phase) { _, newPhase in
      if newPhase != .active { voice.stop() }
    }.onDisappear {
      voice.stop()
      voice.onText = nil
    }
    .task(id: item.id) {
      if model.spokenReview == item.id {
        try? await Task.sleep(for: .milliseconds(460))
        if !Task.isCancelled && !voice.listening { listen() }
      }
      try? await Task.sleep(for: .seconds(45))
      if !Task.isCancelled, model.offer?.id == item.id {
        voice.stop()
        model.cancel()
        model.reply("Review expired. Ask again.", read: false)
      }
    }
  }
  private func listen() {
    guard phase == .active, model.offer?.id == item.id else { return }
    feedback = ""
    voice.onText = { text in
      guard phase == .active, model.offer?.id == item.id else { return }
      switch ShortcutBinding.normalize(text) {
      case "run once": model.confirm(item.id)
      case "cancel", "stop", "never mind", "nevermind":
        model.cancel()
        model.reply("Cancelled.", read: false)
      default: feedback = "No action taken. Say only “Run once” or “Cancel”."
      }
    }
    voice.toggle()
  }
}
