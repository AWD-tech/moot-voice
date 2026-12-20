import MessageUI
import SwiftUI

struct ControlView: View {
  @ObservedObject var model: Assistant
  @State private var phrase = ""
  @State private var shortcut = ""
  @State private var showBinding = false
  @State private var translation = false

  var body: some View {
    NavigationStack {
      List {
        StandaloneControlSection(session: model.standalone)
        TrialSection(session: model.calculator, review: model.reviewNavigation)
        GestureStudio(coach:model.gestures,session:model.calculator)
        WatchLearnSection(model: model, session: model.calculator)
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
            SocialExamples.requests, id: \.self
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
          Text("Tap to edit a request in Talk. Opening, scrolling and app searches start when you send it.")
        }
        Section {
          Text(
            "Turn on Voice Control in Settings → Accessibility. Then speak directly to your iPhone."
          )
          Text("“Open Instagram” → “Tap Search”")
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
              if let language = binding.translationLanguage {
                model.selected = 0
                if model.input.isEmpty { model.input = "Translate hello into " + language }
              } else {
                model.send(binding.phrase)
              }
            } label: {
              VStack(alignment: .leading) {
                Text(binding.phrase).foregroundStyle(.primary)
                Text(binding.name).foregroundStyle(.secondary).font(.subheadline)
              }
            }
          }.onDelete { model.removeBindings($0) }
          Button {
            translation = false
            phrase = ""
            shortcut = ""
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
            "Clock tabs and general app switching require a supervised Xcode session. Moot cannot freely tap other apps when running alone."
          )
          .font(.footnote).foregroundStyle(.secondary)
        } header: {
          Text("Supervised controls")
        }
      }.navigationTitle("Phone")
        .sheet(isPresented: $showBinding) {
          NavigationStack {
            Form {
              Picker("Command type", selection: $translation) {
                Text("Exact phrase").tag(false)
                Text("Translation").tag(true)
              }.pickerStyle(.segmented)
                .onChange(of: translation) { _, _ in phrase = "" }
              Section(translation ? "Target language" : "When I say") {
                TextField(translation ? "Japanese" : "Start my commute", text: $phrase)
              }
              Section("Run my shortcut named") {
                TextField(translation ? "Translate to Japanese" : "Morning route", text: $shortcut)
                  .autocorrectionDisabled()
              }
              Text(
                "Each run needs a new confirmation. Your shortcut may share data or change settings."
              )
              if translation {
                Section("Set up one shortcut per language") {
                  Text(
                    "In Shortcuts, translate Shortcut Input into your target language and return the translated text. Save it under the name above."
                  )
                  Link(
                    "Create in Shortcuts", destination: URL(string: "shortcuts://create-shortcut")!)
                  Text(
                    "Say “Translate hello into Chinese”. Once it returns, try “Now in Japanese”. Both languages need a shortcut."
                  )
                }
              }
              if let item = ShortcutBinding(
                phrase: phrase, name: shortcut, translation: translation),
                model.bindings.contains(where: { $0.phrase == item.phrase })
              {
                Text(
                  translation
                    ? "That language is already linked." : "That phrase is already in use.")
              }
            }.navigationTitle("Voice command").navigationBarTitleDisplayMode(.inline)
              .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                  Button("Cancel") { showBinding = false }
                }
                ToolbarItem(placement: .confirmationAction) {
                  Button("Save") {
                    if model.addBinding(phrase: phrase, name: shortcut, translation: translation) {
                      phrase = ""
                      shortcut = ""
                      showBinding = false
                    }
                  }.disabled(
                    !model.canAdd(phrase: phrase, name: shortcut, translation: translation))
                }
              }
          }
        }
    }
  }
}

struct MessageDraft: UIViewControllerRepresentable {
  let bodyText: String
  var recipient: String? = nil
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
    if let recipient { editor.recipients = [recipient] }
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
          voice.listening ? (item.action.isMessageSend ? "Say “Send now” or “Cancel”" : "Say “Run once” or “Cancel”") : "Speak confirmation",
          systemImage: voice.listening ? "waveform" : "mic")
      }.frame(minHeight: 44)
      if case .translation = item.action {
        Text("To change languages, say “Actually, in Japanese”.").font(.footnote)
      }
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
        if let words = item.action.messageReadback, model.aloud {
          voice.speak(words, rate: Float(model.speed))
          while !Task.isCancelled && voice.speaking && Date().timeIntervalSince(item.issued) < 40 {
            try? await Task.sleep(for: .milliseconds(100))
          }
        } else if case .translation(let translation) = item.action, model.aloud {
          voice.speak(
            "Translate into " + translation.language + " with " + translation.binding.name + ". "
              + translation.source + ". Confirm, cancel or change the language after I finish.", rate: Float(model.speed))
          while !Task.isCancelled && voice.speaking && Date().timeIntervalSince(item.issued) < 40 {
            try? await Task.sleep(for: .milliseconds(100))
          }
        }
        try? await Task.sleep(for: .milliseconds(460))
        if !Task.isCancelled && !voice.listening && !voice.speaking && voice.status.isEmpty {
          listen()
        }
      }
      try? await Task.sleep(for: .seconds(max(0, 45 - Date().timeIntervalSince(item.issued))))
      if !Task.isCancelled, model.offer?.id == item.id {
        voice.stop()
        model.cancel()
        model.reply("Review expired. Ask again.", read: false)
      }
    }
  }
  private func listen() {
    guard phase == .active, !voice.speaking, model.offer?.id == item.id else { return }
    feedback = ""
    voice.onText = { text in
      guard phase == .active, !voice.speaking, model.offer?.id == item.id else { return }
      if !model.decide(text, id: item.id) {
        feedback = item.action.isMessageSend ? "No action taken. Say “Send now” or “Cancel”." : "No action taken. Say only “Run once” or “Cancel”."
      }
    }
    voice.toggle(requireFinal: true)
  }
}
