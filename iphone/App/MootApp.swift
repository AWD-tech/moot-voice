import EventKitUI
import PhotosUI
import SwiftUI

#if !MOOT_SMOKE
  @main struct MootApp: App {
    @StateObject private var model = Assistant()
    var body: some Scene {
      WindowGroup { Root(model: model) }
    }
  }

#endif

struct Root: View {
  @ObservedObject var model: Assistant
  @Environment(\.scenePhase) private var scene
  @State private var chosen: PhotosPickerItem?
  private var voice: Voice { model.voice }
  var body: some View {
    TabView(selection: $model.selected) {
      NavigationStack {
        Home(model: model, voice: voice)
          .navigationTitle("Moot").navigationBarTitleDisplayMode(.inline)
          .toolbar {
            ToolbarItem(placement: .topBarLeading) {
              Button {
                model.aloud.toggle()
                if !model.aloud { voice.stop() }
              } label: {
                Label(
                  model.aloud ? "Mute replies" : "Speak replies",
                  systemImage: model.aloud ? "speaker.wave.2" : "speaker.slash"
                )
                .symbolRenderingMode(.monochrome).foregroundStyle(Color.primary)
              }
            }
            ToolbarItem(placement: .topBarTrailing) {
              Button {
                model.cancel()
                model.settings = true
              } label: {
                Label("Settings", systemImage: "gearshape")
              }
            }
          }
      }.tabItem { Label("Talk", systemImage: "waveform") }.tag(0)
      NavigationStack { WorkList(model: model) }
        .tabItem { Label("Work", systemImage: "checklist") }.tag(1)
      NavigationStack { MacPairingView().navigationTitle("Pair a Mac") }
        .tabItem { Label("Mac", systemImage: "laptopcomputer") }.tag(2)
      Group {
        if model.supervised {
          LabView(request: $model.deviceRequest)
        } else {
          ControlView(model: model)
        }
      }.tabItem { Label("Phone", systemImage: "iphone") }.tag(3)
    }
    .onChange(of: model.selected) { _, value in if value != 0 { model.cancel() } }
    .onChange(of: scene) { _, value in
      if value == .active {
        model.foreground()
        shortcut()
      }
      if value == .background { model.background() }
      if value != .active && model.offer != nil { model.cancel() }
    }
    .onAppear {
      if model.supervised { model.selected = 3 }
      shortcut()
    }
    .onReceive(NotificationCenter.default.publisher(for: ShortcutInbox.opened)) { _ in shortcut() }
    .onReceive(
      NotificationCenter.default.publisher(
        for: UIApplication.protectedDataWillBecomeUnavailableNotification)
    ) { _ in model.protect() }
    .onOpenURL { model.callback($0) }
    .photosPicker(isPresented: $model.picker, selection: $chosen, matching: .images)
    .onChange(of: chosen) { _, value in
      if let value {
        model.scan(value)
        chosen = nil
      }
    }
    .sheet(isPresented: $model.settings) { Preferences(model: model) }
    .sheet(item: $model.sheet) { item in
      switch item {
      case .share(let text): ShareSheet(text: text)
      case .draft(.message, let text):
        MessageDraft(bodyText: text, done: model.finishEditor).interactiveDismissDisabled()
      case .draft(.email, let text):
        EmailDraft(bodyText: text, done: model.finishEditor).interactiveDismissDisabled()
      case .draft(.event, let title):
        EventSheet(title: title) { result in
          model.finishEditor(
            result == .saved ? "Calendar reported a save." : "Calendar draft closed.")
        }.interactiveDismissDisabled()
      case .event:
        EventSheet { result in
          model.sheet = nil
          model.reply(
            result == .saved ? "Calendar reported a save." : "Calendar draft closed.", read: false)
        }.interactiveDismissDisabled()
      }
    }
    .sheet(item: $model.offer, onDismiss: { model.didCloseReview() }) { item in
      NavigationStack {
        ScrollView {
          Text(verbatim: item.action.detail).font(.title3).frame(
            maxWidth: .infinity, alignment: .leading
          ).padding()
        }.navigationTitle(item.action.title).navigationBarTitleDisplayMode(.inline)
          .safeAreaInset(edge: .bottom) {
            VStack {
              SpeakDecision(model: model, item: item)
              Button(item.action.title) { model.confirm(item.id) }
                .buttonStyle(.borderedProminent).controlSize(.large)
              Button("Cancel", role: .cancel) {
                model.cancel()
                model.reply("Cancelled.", read: false)
              }
              .frame(minHeight: 44)
            }.padding()
          }
      }.presentationDetents([.medium, .large])
    }
    .overlay { if scene == .background { Color(uiColor: .systemBackground).ignoresSafeArea() } }
  }
  func shortcut() {
    guard scene == .active,
      let until = UserDefaults.standard.object(forKey: ShortcutInbox.key) as? Date
    else { return }
    UserDefaults.standard.removeObject(forKey: ShortcutInbox.key)
    if until > Date(), !voice.listening, model.sheet == nil, !model.settings, !model.picker {
      model.talk()
    }
  }
}

struct Home: View {
  @ObservedObject var model: Assistant
  @ObservedObject var voice: Voice
  @State private var showRecordingInfo = false
  @FocusState var keyboard: Bool
  @Environment(\.colorScheme) private var color
  var status: String {
    if voice.listening { return model.capture.armed ? "Recording draft · 45s max" : "Listening" }
    if model.waitingForShortcut { return "Waiting for Shortcuts" }
    if let speaker = voice.speakingVoice {
      return voice.preparingSpeech ? "Preparing · \(speaker.rawValue)" : "Speaking · \(speaker.rawValue)"
    }
    if model.busy { return "Working" }
    return "Ready"
  }
  var body: some View {
    ScrollView {
      VStack(spacing: 22) {
        if let task = model.board.active {
          Button {
            model.selected = 1
          } label: {
            Label(task.title, systemImage: "circle.inset.filled").lineLimit(2)
              .font(.subheadline.weight(.medium)).padding(.horizontal, 14).frame(minHeight: 44)
              .background(.thinMaterial, in: Capsule())
          }.accessibilityHint("Open tasks")
        }
        VStack(spacing: 12) {
          Button {
            keyboard = false
            model.talk()
          } label: {
            Image(systemName: voice.listening ? "waveform" : "mic.fill")
              .font(.system(size: 40, weight: .medium)).frame(width: 106, height: 106)
              .foregroundStyle(Color(uiColor: .systemBackground))
              .background(Color.primary, in: Circle())
              .overlay { if voice.listening { Circle().stroke(.green, lineWidth: 4) } }
              .padding(10).background(.ultraThinMaterial, in: Circle())
              .shadow(color: .black.opacity(0.12), radius: 15, y: 6)
          }
          .buttonStyle(.plain).accessibilityLabel(
            voice.listening ? "Finish speaking" : "Start listening"
          )
          .accessibilityHint("One request at a time. Tap again to finish.")
          .accessibilityIdentifier("microphone").accessibilityInputLabels([
            "Microphone", "Start listening", "Talk to Moot",
          ])
          Text(status).font(.headline).foregroundStyle(.secondary)
          if voice.speaking || voice.listening || model.busy || model.waitingForShortcut {
            Button("Stop", systemImage: "stop.fill") { model.send("stop") }
              .controlSize(.large).buttonStyle(.bordered).accessibilityIdentifier("stop")
          }
        }.padding(.top, 12)
        VStack(spacing: 10) {
          if !model.request.isEmpty && !voice.listening {
            Text(verbatim: model.request).font(.subheadline).foregroundStyle(.secondary)
          }
          Text(
            verbatim: voice.listening
              ? (voice.interim.isEmpty ? "Go ahead…" : voice.interim) : model.answer
          )
          .font(.system(.title2, design: .rounded, weight: .semibold)).multilineTextAlignment(
            .center
          )
          .accessibilityIdentifier("answer").textSelection(.enabled)
          if voice.speaking { WoofCredit() }
          if !voice.status.isEmpty { Text(voice.status).font(.callout).foregroundStyle(.secondary) }
          if model.showProviderSetup {
            Button("Choose chat provider") {
              model.cancel()
              model.settings = true
            }
            .buttonStyle(.borderedProminent).controlSize(.large)
          }
          if model.saveWarning {
            Text("Local storage is unavailable. New changes may be lost.").foregroundStyle(.orange)
          }
        }
        if let photo = model.photo {
          Screenshot(photo: photo, box: model.highlight)
          HStack {
            Button("Read text") { model.send("Read screenshot") }
            Button("Remove", role: .destructive) { model.clearImage() }
          }.buttonStyle(.bordered).controlSize(.large)
        } else if !voice.listening && !model.busy {
          VStack(spacing: 6) {
            suggestion("Record a voice draft", icon: "waveform.badge.mic") {
              showRecordingInfo = true
            }.disabled(!model.input.isEmpty)
              .confirmationDialog(
                "Record one voice draft?", isPresented: $showRecordingInfo,
                titleVisibility: .visible
              ) {
                Button("Start recording") { model.startDraft() }
                Button("Cancel", role: .cancel) {}
              } message: {
                Text(
                  "Recording can continue after switching apps for up to 45 seconds. Return to Moot to stop or send. Nothing runs automatically."
                )
              }
            suggestion("Choose a screenshot", icon: "photo") { model.choose() }
            suggestion("Phone actions", icon: "iphone") { model.selected = 3 }
            suggestion("Add a task", icon: "plus.circle") {
              model.input = "Add task "
              keyboard = true
            }
            suggestion("Take a note", icon: "square.and.pencil") {
              model.input = "Note "
              keyboard = true
            }
          }.padding(.top, 6)
        }
      }.padding(.horizontal, 22).frame(maxWidth: 610).frame(maxWidth: .infinity)
    }
    .scrollDismissesKeyboard(.interactively)
    .background {
      LinearGradient(
        colors: [
          Color(red: 0.53, green: 0.63, blue: 0.37).opacity(color == .dark ? 0.20 : 0.17),
          Color(uiColor: .systemBackground),
        ], startPoint: .top, endPoint: .bottom
      ).ignoresSafeArea()
    }
    .safeAreaInset(edge: .bottom) {
      HStack {
        TextField("Ask Moot", text: $model.input, axis: .vertical).lineLimit(1...4)
          .focused($keyboard).font(.body).padding(.leading, 18).accessibilityIdentifier("request")
        Button {
          keyboard = false
          voice.cue(.send)
          model.send(model.input)
        } label: {
          Image(systemName: "arrow.up").font(.title3.bold()).frame(width: 46, height: 46)
            .foregroundStyle(Color(uiColor: .systemBackground)).background(.primary, in: Circle())
        }.accessibilityLabel("Send").accessibilityIdentifier("send")
          .disabled(model.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      }.padding(6).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 30))
        .padding(.horizontal, 16).padding(.vertical, 10).frame(maxWidth: 650)
    }
  }
  func suggestion(_ title: String, icon: String, action: @escaping () -> Void) -> some View {
    Button(action: action) {
      HStack(spacing: 12) {
        Image(systemName: icon).frame(width: 24)
        Text(title).multilineTextAlignment(.leading)
        Spacer()
        Image(systemName: "chevron.right").font(.footnote.weight(.medium)).foregroundStyle(
          .secondary)
      }.padding(.horizontal, 14).frame(minHeight: 48)
    }.tint(.primary).background(.thinMaterial, in: RoundedRectangle(cornerRadius: 17))
  }
}

struct Screenshot: View {
  let photo: UIImage
  let box: CGRect?
  var body: some View {
    Image(uiImage: photo).resizable().scaledToFit()
      .overlay {
        GeometryReader { proxy in
          if let box {
            let size = proxy.size
            let d = max(26, max(size.width * box.width, size.height * box.height) + 12)
            Circle().stroke(.black, lineWidth: 6).overlay(Circle().stroke(.white, lineWidth: 3))
              .frame(width: d, height: d)
              .position(x: size.width * box.midX, y: size.height * (1 - box.midY))
          }
        }.allowsHitTesting(false)
      }
      .frame(maxHeight: 380).accessibilityLabel("Your selected screenshot")
  }
}

struct WorkList: View {
  @ObservedObject var model: Assistant
  @State private var task = ""
  var body: some View {
    List {
      Section("Tasks") {
        HStack {
          TextField("New task", text: $task)
          Button("Add") {
            if model.board.add(task) {
              task = ""
              model.save()
            }
          }
          .disabled(
            task.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || task.count > 160
              || model.board.items.count >= 100)
        }
        ForEach(Array(model.board.items.enumerated()), id: \.element.id) { index, item in
          VStack(alignment: .leading, spacing: 7) {
            Text("\(index+1). \(item.title)").font(.body.weight(.medium))
            HStack {
              Text(item.state.rawValue.capitalized).font(.footnote).foregroundStyle(.secondary)
              Spacer()
              if item.state == .active {
                Button("Pause") {
                  model.board.pause()
                  model.save()
                }
                Button("Finish") {
                  model.board.finish(item.id)
                  model.save()
                }
              } else if item.state != .finished {
                Button("Resume") {
                  model.board.resume(item.id)
                  model.save()
                }
              }
            }.buttonStyle(.bordered).controlSize(.regular)
          }
        }
      }
      Section("Your note") {
        TextField("Start writing", text: $model.note, axis: .vertical)
          .lineLimit(4...20).onChange(of: model.note) { _, _ in model.save() }
        HStack {
          Button("Read aloud") { model.send("Read my note") }
          Spacer()
          Button("Share") { model.send("Share note") }
        }.buttonStyle(.bordered).disabled(model.note.isEmpty)
      }
      Section {
        Button("New calendar event") { model.send("New event") }
      } footer: {
        Text(
          "Tasks and notes stay on this device. Starting a task tracks its status. It won’t run an app in the background."
        )
      }
    }.navigationTitle("Work")
  }
}

private struct WoofCredit: View {
  var body: some View {
    Link("Voice by Underdog Woof", destination: URL(string: "https://underdog.ai")!)
      .font(.footnote)
  }
}

struct Preferences: View {
  @Environment(\.dismiss) private var dismiss
  @ObservedObject var model: Assistant
  @AppStorage("interactionSounds") private var sounds = true
  var body: some View {
    NavigationStack {
      Form {
        ProviderSettings(model: model)
        NavigationLink("Hands-free access") { SystemAccessGuide() }
        Section("Voice") {
          Toggle("Speak replies", isOn: model.$aloud)
          Picker("Reply voice", selection: model.voice.$replyVoice) {
            ForEach(ReplyVoice.allCases, id: \.self) { Text($0.rawValue) }
          }
          VStack(alignment: .leading, spacing: 6) {
            Text("Juno and Mira read English replies on this iPhone. If Woof is unavailable, replies stay on screen.")
              .font(.footnote)
            WoofCredit()
          }
          Toggle("Button sounds", isOn: $sounds)
          Toggle("Listen for confirmation", isOn: model.$voiceReview)
          Text(
            "After a spoken request, listen again for “Run once” or “Cancel”. With spoken replies on, Moot reads translation details aloud first. Nearby voices can also respond."
          ).font(.footnote)
          Slider(value: model.$speed, in: 0.3...0.62, step: 0.01) { Text("Speech rate") }
            .accessibilityLabel("Speech rate")
        }
        Section("Try saying") {
          ForEach(
            [
              "Remind me to pack lunch", "Run shortcut Morning Light",
              "Run shortcut Log Note with input Pick up milk",
              "New task plan the trip", "Resume task 1", "Note pack a charger",
              "Add to note sunglasses", "Read my note", "Read screenshot", "Circle Save",
              "Show on map Toronto", "New event", "Stop",
            ], id: \.self
          ) { Text($0) }
        }
        Text(
          "Listening requires an installed on-device language. Tap the microphone to interrupt a spoken reply. See Phone for app actions and your shortcuts."
        )
      }.navigationTitle("Settings").toolbar { Button("Done") { dismiss() } }
    }
  }
}

struct ShareSheet: UIViewControllerRepresentable {
  let text: String
  func makeUIViewController(context: Context) -> UIActivityViewController {
    UIActivityViewController(activityItems: [text], applicationActivities: nil)
  }
  func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
struct EventSheet: UIViewControllerRepresentable {
  var title: String? = nil
  let completion: (EKEventEditViewAction) -> Void
  final class Delegate: NSObject, EKEventEditViewDelegate {
    var callback: (EKEventEditViewAction) -> Void
    init(_ callback: @escaping (EKEventEditViewAction) -> Void) { self.callback = callback }
    func eventEditViewController(
      _ controller: EKEventEditViewController, didCompleteWith action: EKEventEditViewAction
    ) { callback(action) }
  }
  func makeCoordinator() -> Delegate { Delegate(completion) }
  func makeUIViewController(context: Context) -> EKEventEditViewController {
    let editor = EKEventEditViewController()
    let store = EKEventStore()
    editor.eventStore = store
    if let title {
      let event = EKEvent(eventStore: store)
      event.title = title
      editor.event = event
    }
    editor.editViewDelegate = context.coordinator
    return editor
  }
  func updateUIViewController(_ controller: EKEventEditViewController, context: Context) {}
}
