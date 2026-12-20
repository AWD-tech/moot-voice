import Contacts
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
  @StateObject private var peerLink = MacPairingLink()
  @ObservedObject var model: Assistant
  @ObservedObject var standalone: StandaloneAgentSession
  @Environment(\.scenePhase) private var scene
  @State private var chosen: PhotosPickerItem?
  private var voice: Voice { model.voice }

  init(model: Assistant) {
    self.model = model
    self.standalone = model.standalone
  }
  var body: some View {
    TabView(selection: $model.selected) {
      NavigationStack {
        Home(model: model, voice: voice, standalone: standalone)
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
      NavigationStack { MacPairingView(link: peerLink).navigationTitle("Pair a Mac") }
        .tabItem { Label("Mac", systemImage: "laptopcomputer") }.tag(2)
      Group {
        if model.supervised {
          LabView(request: $model.deviceRequest)
        } else {
          ControlView(model: model)
        }
      }.tabItem { Label("Phone", systemImage: "iphone") }.tag(3)
    }
    .safeAreaInset(edge: .top, spacing: 0) { WatchLearnBanner(model: model) }
    #if DEBUG && os(iOS) && !targetEnvironment(macCatalyst) && !targetEnvironment(simulator) && !MOOT_SMOKE
    .task {
      let arguments = ProcessInfo.processInfo.arguments
      if arguments.contains("--standalone-selftest") {
        await runStandaloneSelfTest()
      }
      if arguments.contains("--clock-gesture-check") { await model.gestures.checkClock(model.calculator) }
      if let i = arguments.firstIndex(of: "--moot-tailnet"), arguments.indices.contains(i + 1),
         let peer = TailnetAddress(arguments[i + 1]) {
        UserDefaults.standard.set(peer.text, forKey: "lastTailnetPeer")
      }
      if await AutomationProvider.importOnRequest() {
        model.reloadActions()
        model.answer = "OpenRouter connected for actions."
      }
    }
    #endif
    .onChange(of: model.selected) { _, value in
      if value == 1 { model.learning.record(.tasks) }
      if value == 3 && model.calculator.pendingReview != nil { return }
      if value != 0 { model.cancel() }
      else { model.calculator.cancelReview() }
    }
    .onChange(of: scene) { _, value in
      if value == .active {
        peerLink.resume()
        model.foreground()
        shortcut()
      }
      if value == .inactive { model.calculator.pauseChecks() }
      if value == .background {
        peerLink.background()
        ShortcutInbox.clear()
        model.background()
      }
      if value != .active && model.offer != nil { model.cancel() }
    }
    .onAppear {
      if scene == .active { peerLink.resume() }
      if model.supervised { model.selected = 3 }
      else if scene == .active { model.calculator.becameActive() }
      shortcut()
    }
    .onReceive(NotificationCenter.default.publisher(for: ShortcutInbox.opened)) { _ in shortcut() }
    .onReceive(NotificationCenter.default.publisher(for: UIApplication.protectedDataDidBecomeAvailableNotification)) { _ in
      if scene == .active { peerLink.resume() }
    }
    .onReceive(
      NotificationCenter.default.publisher(
        for: UIApplication.protectedDataWillBecomeUnavailableNotification)
    ) { _ in
      peerLink.pause()
      ShortcutInbox.clear()
      model.standalone.handleDeviceLocked()
      model.protect()
    }
    .onDisappear { ShortcutInbox.clear() }
    .onReceive(NotificationCenter.default.publisher(for: .CNContactStoreDidChange)) { _ in
      model.clearDirectMessage()
    }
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
      case .addressed(let message):
        MessageDraft(bodyText: message.body, recipient: message.number, done: model.finishEditor)
          .interactiveDismissDisabled()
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
    .sheet(item: Binding(
      get: { standalone.pendingApproval },
      set: { if $0 == nil { standalone.denyPending() } }
    )) { pending in
      AgentApprovalSheet(
        pending: pending,
        onApprove: { standalone.approvePending() },
        onDeny: { standalone.denyPending() }
      )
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
  private func shortcut() {
    let idle = !model.supervised && !model.busy && !model.waitingForShortcut && !model.handsFree
      && !voice.listening && !voice.speaking && !model.capture.armed
      && model.offer == nil && model.sheet == nil && !model.settings && !model.picker
      && model.calculator.pendingReview == nil && !model.calculator.running
      && model.calculator.approvalWindow == nil && model.learning.idle
      && model.replyDraft == nil && model.input.isEmpty
    // Siri may finish resolving the request just before the scene activates.
    guard let request = ShortcutInbox.take(
      ready: idle && UIApplication.shared.isProtectedDataAvailable,
      active: scene == .active && UIApplication.shared.applicationState == .active
    ) else { return }
    switch request {
    case .listen: model.talk()
    case .command(let text):
      // Shortcuts input never opens an automatic voice confirmation.
      model.send(text, spoken: false, allowSendShortcut: false)
    }
  }

  #if DEBUG && os(iOS) && !targetEnvironment(macCatalyst) && !targetEnvironment(simulator) && !MOOT_SMOKE
  private func runStandaloneSelfTest() async {
    print("[SELFTEST] nativeLinked=\(CoreDevicePhoneDriver.isNativeLinked)")
    await standalone.refreshState()
    print("[SELFTEST] tunnelState=\(standalone.tunnel.state)")
    let route = VPNRouteCheck.status(for: .standard)
    print("[SELFTEST] vpnRoute=\(route)")
    let saved = CoreDevicePairingStore.load()
    print("[SELFTEST] paired=\(saved != nil) peer=\(saved?.peerID ?? "none")")
    print("[SELFTEST] visionKeyConfigured=\(AutomationProvider.readVisionKey() != nil) model=\(AutomationProvider.visionConfig().model)")
    guard let saved else {
      if !standalone.tunnel.state.isConnected {
        print("[SELFTEST] connecting existing tunnel profile...")
        await standalone.connectTunnel()
        print("[SELFTEST] tunnelStateAfter=\(standalone.tunnel.state) vpnRouteAfter=\(VPNRouteCheck.status(for: .standard))")
      }
      do {
        let receipt = try await standalone.driver.startPairing(hostName: "Moot")
        print("[SELFTEST] pairStart OK id=\(receipt.identifier) port=\(receipt.port) txtKeys=\(receipt.txt.map(\.0))")
        await standalone.driver.cancelPairing()
      } catch {
        print("[SELFTEST] pairStart ERROR \(error.localizedDescription)")
      }
      print("[SELFTEST] DONE (ready for 1-time 6-digit Developer Mode pairing in Phone tab)")
      return
    }
    if !standalone.tunnel.state.isConnected {
      print("[SELFTEST] connecting tunnel...")
      await standalone.connectTunnel()
      print("[SELFTEST] tunnelStateAfter=\(standalone.tunnel.state) vpnRouteAfter=\(VPNRouteCheck.status(for: .standard))")
    }
    do {
      print("[SELFTEST] connecting CoreDevice at 10.7.0.1:49152...")
      try await standalone.driver.connect(plistBase64: saved.plistBase64, configuration: .standard)
      let f1 = try await standalone.driver.captureFrame()
      print("[SELFTEST] capture1 OK \(f1.width)x\(f1.height) bytes=\(f1.pngData.count) hash=\(f1.contentHash.prefix(12))")
      try await standalone.driver.openApp(bundleID: "com.apple.calculator")
      try? await Task.sleep(for: .milliseconds(900))
      let f2 = try await standalone.driver.captureFrame()
      print("[SELFTEST] openApp(Calculator) + capture2 OK \(f2.width)x\(f2.height) changed=\(f1.contentHash != f2.contentHash)")
      await standalone.driver.releaseAll()
      print("[SELFTEST] PASS")
    } catch {
      print("[SELFTEST] ERROR \(error.localizedDescription)")
    }
  }
  #endif
}

enum SocialExamples {
  static let requests = [
    "Scroll YouTube Shorts", "Scroll X", "Search YouTube for street photography", "Search Reddit for mechanical keyboards",
    "Open Instagram", "Search Pinterest for poster design", "Search GitHub for SwiftUI",
    "Open Twitch", "Open Discord"
  ]
}

struct Home: View {
  @ObservedObject var model: Assistant
  @ObservedObject var voice: Voice
  @ObservedObject var standalone: StandaloneAgentSession
  @State private var showRecordingInfo = false
  @FocusState var keyboard: Bool
  @Environment(\.colorScheme) private var color
  var status: String {
    if voice.listening { return model.capture.armed ? "Recording draft · 45s max" : "Listening" }
    if model.waitingForShortcut { return "Waiting for Shortcuts" }
    if let speaker = voice.speakingVoice {
      return voice.preparingSpeech ? "Preparing · \(speaker.rawValue)" : "Speaking · \(speaker.rawValue)"
    }
    if standalone.isRunning { return standalone.agentStatus.displayLine }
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
          if model.handsFree || (!voice.speaking && !voice.listening && !model.busy && model.input.isEmpty) {
            Button(model.handsFree ? "Stop listening" : "Keep listening across apps") {
              if model.handsFree { model.talk() } else { model.startHandsFree() }
            }.buttonStyle(.bordered).controlSize(.small)
            if model.handsFree {
              Text("Say “Hey Moot” first. Say “Stop listening” to end.")
                .font(.footnote).foregroundStyle(.secondary)
            }
          }
          if voice.speaking || voice.listening || model.busy || model.waitingForShortcut || standalone.isRunning {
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
          if let app = model.teachingApp, model.learning.canStart {
            if model.provider.external && model.knowledge.guides[app] != nil {
              Button("Research with " + model.provider.rawValue) { model.researchWithProvider(app) }
            }
            DemoImportButton { steps in
              model.learning.preview([.lesson(app)] + steps)
              model.selected = 3
            }
          }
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
        if model.replyDraft != nil {
          ReplyEditor(model: model)
        } else if let photo = model.photo {
          Screenshot(photo: photo, box: model.highlight)
          HStack {
            Button("Read text") { model.send("Read screenshot") }
            Button("Reply") { model.send("Draft a reply") }
            Button("Remove", role: .destructive) { model.clearImage() }
          }.buttonStyle(.bordered).controlSize(.large)
        } else if !voice.listening && !model.busy {
          VStack(spacing: 6) {
            if model.input.isEmpty && !model.handsFree && !voice.speaking {
              ScrollView(.horizontal, showsIndicators: false) {
                HStack {
                  ForEach(SocialExamples.requests, id: \.self) { example in
                    Button(example) { model.input = example; keyboard = true }
                      .buttonStyle(.bordered).buttonBorderShape(.capsule)
                      .accessibilityHint("Edit this request before running it")
                  }
                }
              }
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
        Menu {
          Button("Choose a screenshot", systemImage: "photo") { model.choose() }
          Button("Draft a reply", systemImage: "bubble.left.and.text.bubble.right") {
            model.send("Draft a reply")
          }.disabled(!model.input.isEmpty)
          Button("Record a voice draft", systemImage: "waveform.badge.mic") {
            showRecordingInfo = true
          }.disabled(!model.input.isEmpty)
        } label: {
          Image(systemName: "plus").font(.title3.weight(.medium)).frame(width: 44, height: 44)
        }
        .tint(.primary).accessibilityLabel("Attachments and drafts")
        .disabled(voice.listening || model.busy || model.waitingForShortcut)
        .confirmationDialog("Record one voice draft?", isPresented: $showRecordingInfo, titleVisibility: .visible) {
          Button("Start recording") { model.startDraft() }
          Button("Cancel", role: .cancel) {}
        } message: {
          Text("Recording can continue for up to 45 seconds after switching apps. Return to Moot to review your draft. Nothing runs automatically.")
        }
        TextField("Ask Moot", text: $model.input, axis: .vertical).lineLimit(1...4)
          .focused($keyboard).font(.body).autocorrectionDisabled().accessibilityIdentifier("request")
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

}

private struct ReplyEditor: View {
  @ObservedObject var model: Assistant
  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Reply draft").font(.headline)
        Spacer()
        Button("Discard", role: .destructive) { model.send("Discard reply") }
      }
      TextField("Message to answer", text: Binding(
        get: { model.replyDraft?.source ?? "" }, set: { model.replyDraft?.source = $0 }
      ), axis: .vertical)
      .lineLimit(1...5).accessibilityLabel("Message to answer")
      if let snapshot = model.snapshot, snapshot.fresh(at: Date()) {
        Menu("Select a line from screenshot") {
          ForEach(snapshot.lines.indices, id: \.self) { index in
            let value = snapshot.lines[index].text
            if ReplyDraft.valid(value) {
              Button {
                guard model.snapshot?.id == snapshot.id, snapshot.fresh(at: Date()) else { return }
                model.replyDraft?.source = value
              } label: { Text(verbatim: value) }
            }
          }
        }
      }
      Button("Suggest a reply", systemImage: "sparkles") { model.suggestReply() }
        .disabled(model.replyDraft?.prompt == nil || model.replyDraft?.body != "")
      Divider()
      TextField("Your reply", text: Binding(
        get: { model.replyDraft?.body ?? "" }, set: { model.replyDraft?.body = $0 }
      ), axis: .vertical).lineLimit(1...6).accessibilityLabel("Your reply")
      ViewThatFits(in: .horizontal) {
        HStack { destinations }
        VStack(alignment: .leading) { destinations }
      }.disabled(!ReplyDraft.valid(model.replyDraft?.body ?? ""))
      Text("You choose the recipient and send. Drafts clear when you leave Moot.")
        .font(.footnote).foregroundStyle(.secondary)
    }.textFieldStyle(.roundedBorder).buttonStyle(.bordered).controlSize(.large)
      .padding().background(.thinMaterial, in: RoundedRectangle(cornerRadius: 22))
      .disabled(model.busy || model.waitingForShortcut)
  }

  @ViewBuilder private var destinations: some View {
    Button("Messages", systemImage: "message") { model.routeDraft(share: false) }
    Button("Share", systemImage: "square.and.arrow.up") { model.routeDraft(share: true) }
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
              model.learning.record(.newTask)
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
        Section("Messages") {
          Toggle("Use my send shortcut", isOn: model.$useSendShortcut)
          Text("When enabled, saying “Text Alex saying I’m on my way and send” in Moot can send immediately. Other voices can trigger it. Without “and send”, review the draft in Messages.")
          DisclosureGroup("Set up a trusted shortcut") {
            Text("In Shortcuts, create Moot Send Message. Get Dictionary from Shortcut Input. Get the values for recipient and message separately. Use Send Message with the message value as text and the recipient value as the only destination. Check both values with a preview before enabling this option.")
            Text("Only enable this for a shortcut you trust. It receives the number and text and may send immediately. Moot can’t inspect it or check delivery.")
          }
        }.font(.callout)
        Section("Try saying") {
          ForEach(
            SocialExamples.requests, id: \.self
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
