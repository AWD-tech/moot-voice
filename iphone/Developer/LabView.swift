import SwiftUI

/// The launch capability exists for the lifetime of an Xcode UI test only.
struct LabView: View {
  @Binding private var request: DeviceCommand?
  @State private var run: LabSession?
  @State private var receipt = ""
  @StateObject private var voice = Voice()
  @State private var feedback = ""
  @State private var command = ""
  @State private var practice = "Hello Moot"
  @State private var task: Task<Void, Never>?
  init(request: Binding<DeviceCommand?>) {
    _request = request
    let args = ProcessInfo.processInfo.arguments
    if let i = args.firstIndex(of: "-supervisedSession"), i + 1 < args.count,
      let key = UUID(uuidString: args[i + 1])
    {
      _run = State(initialValue: LabSession(id: key))
    }
  }
  var body: some View {
    NavigationStack {
      Form {
        if run == nil {
          Section {
            Label("Start a supervised session", systemImage: "macbook.and.iphone").font(.headline)
            Text(
              "Run the MootSupervised test from Xcode on your own unlocked iPhone. Review each request before it runs."
            )
            Text(
              "Use the runner to open supported apps, navigate Clock or calculate in Calculator. Moot Pad is optional for practice. Stop the test in Xcode to interrupt it."
            )
          }
        }
        if let session = run, session.pending == nil {
          Section {
            Button(voice.listening ? "Finish speaking" : "Speak a command", systemImage: "mic.fill")
            {
              let reviewed = session.proposed?.nonce
              voice.onText = { text in
                switch text.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ".!? "))
                {
                case "cancel", "stop":
                  run?.cancel()
                  feedback = "Cancelled."
                case "run once", "confirm":
                  guard let reviewed, run?.proposed?.nonce == reviewed else {
                    feedback = "Review a command first."
                    return
                  }
                  run?.confirm(reviewed)
                  feedback = ""
                default:
                  if let action = LabAction.parse(text) {
                    propose(action)
                    feedback = "Say “Run once” in a second request to approve."
                  } else {
                    run?.cancel()
                    feedback =
                      "Try “Check reviewed”, “Read heading”, “Scroll down” or “Type Hello Moot”."
                  }
                }
              }
              voice.toggle(requireFinal: reviewed != nil)
            }
            if voice.listening { Text(voice.interim) }
            if !voice.status.isEmpty { Text(voice.status) }
            if !feedback.isEmpty { Text(feedback).font(.footnote) }
          }
        }
        if let session = run, let ticket = session.pending ?? session.proposed {
          Section(
            session.pending == nil ? "Review in \(ticket.action.appName)" : "Waiting for the runner"
          ) {
            Text(ticket.action.label).font(.headline)
            if case .device = ticket.action {
              Text(
                "This opens a real app. Return to Moot within a minute for the result. Xcode may record test diagnostics. Avoid private screens."
              ).font(.footnote)
            }
            if session.pending == nil {
              Button("Run once in \(ticket.action.appName)") {
                voice.stop()
                run?.confirm(ticket.nonce)
              }
              .accessibilityIdentifier("runOnce")
            } else {
              Text("Runner request").accessibilityIdentifier("ticket")
                .accessibilityValue(ticket.encoded)
              TextField("Runner receipt", text: $receipt)
                .autocorrectionDisabled().textInputAutocapitalization(.never)
                .accessibilityIdentifier("receipt")
                .onChange(of: receipt) { _, value in
                  run?.receive(value)
                  if run?.pending == nil { receipt = "" }
                }
              Text(
                "Stop the test in Xcode to interrupt a gesture. Cancelling here discards pending feedback."
              )
            }
            Button("Cancel", role: .destructive) {
              voice.stop()
              run?.cancel()
              receipt = ""
            }
          }
        } else {
          if let message = run?.report, !message.isEmpty {
            Section { Text(message).accessibilityIdentifier("result") }
          }
          Section("On this iPhone") {
            TextField("Open Notes", text: $command).textInputAutocapitalization(.never)
              .autocorrectionDisabled()
            Button("Review app request") {
              if let item = DeviceCommand.parse(command) {
                propose(.device(item))
                command = ""
              }
            }.disabled(DeviceCommand.parse(command) == nil)
            Text(
              "Open Clock, Calendar, Reminders, Notes, Calculator, Maps, Safari, Photos or Music. Try “Show stopwatch” or “Calculate 23 plus 19”. Calculator must be clear."
            ).font(.footnote)
            Button("Show World Clock") { propose(.device(.clock(.world))) }
            Button("Calculate 5 × 5") { propose(.device(.product(5, 5))) }
            Button("Calculate 23 + 19") { propose(.device(.sum(23, 19))) }
          }.disabled(run == nil)
          Section("Moot Pad") {
            ForEach([LabAction.read, .check, .uncheck, .open, .scroll], id: \.label) { action in
              Button(action.label) { propose(action) }
                .accessibilityIdentifier("propose-" + action.label)
            }
            TextField("Practice text", text: $practice).autocorrectionDisabled()
            Button("Review typing") {
              if let action = LabAction.parse("type " + practice) { propose(action) }
            }.disabled(LabAction.parse("type " + practice) == nil)
            Text("Use a short sample with letters and punctuation. This is a disposable page.")
              .font(.footnote)
          }.disabled(run == nil)
        }
      }.navigationTitle("Phone")
    }.onAppear {
      if let command = request, run?.pending == nil { propose(.device(command)) }
      request = nil
    }.onDisappear {
      voice.stop()
      voice.onText = nil
      run?.cancel()
      task?.cancel()
    }
    .onReceive(
      NotificationCenter.default.publisher(for: UIApplication.didEnterBackgroundNotification)
    ) { _ in
      voice.stop()
      if run?.proposed != nil { run?.cancel() }
    }
  }
  private func propose(_ action: LabAction) {
    feedback = ""
    task?.cancel()
    run?.propose(action)
    task = Task { @MainActor in
      try? await Task.sleep(for: .seconds(61))
      if !Task.isCancelled { run?.expire(Date()) }
    }
  }
}
