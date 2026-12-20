import SwiftUI

struct ProviderSettings: View {
  @ObservedObject var model: Assistant
  @Environment(\.openURL) private var openURL
  @State private var shortcutUnavailable = false
  @State private var apiKeyInput = ""
  @State private var invalid = false
  @State private var selectedVisionProvider: VisionProvider = AutomationProvider.visionConfig().provider
  @State private var selectedVisionModel: String = AutomationProvider.visionConfig().model

  var body: some View {
    Section {
      Picker("Vision provider", selection: $selectedVisionProvider) {
        ForEach(VisionProvider.allCases, id: \.self) { Text($0.rawValue).tag($0) }
      }
      .onChange(of: selectedVisionProvider) { _, newProvider in
        selectedVisionModel = newProvider.defaultModel
        AutomationProvider.setVisionConfig(provider: newProvider, model: selectedVisionModel)
        model.reloadActions()
      }
      Picker("Vision model", selection: $selectedVisionModel) {
        ForEach(selectedVisionProvider.presetModels, id: \.self) { Text($0).tag($0) }
      }
      .onChange(of: selectedVisionModel) { _, newModel in
        AutomationProvider.setVisionConfig(provider: selectedVisionProvider, model: newModel)
      }
      if AutomationProvider.chatGPT {
        Label("ChatGPT · Mac session", systemImage: "checkmark.circle")
      } else if model.directActions {
        Label("\(selectedVisionProvider.rawValue) · \(selectedVisionModel)", systemImage: "checkmark.circle")
        Button("Disconnect \(selectedVisionProvider.rawValue)", role: .destructive) {
          AutomationProvider.disconnectVisionKey(for: selectedVisionProvider)
          model.reloadActions()
        }
      } else {
        DisclosureGroup("Connect \(selectedVisionProvider.rawValue)") {
          SecureField("\(selectedVisionProvider.rawValue) API key", text: $apiKeyInput)
            .textInputAutocapitalization(.never).autocorrectionDisabled()
          Button("Connect") {
            AutomationProvider.setVisionConfig(provider: selectedVisionProvider, model: selectedVisionModel)
            invalid = !AutomationProvider.storeVisionKey(apiKeyInput, for: selectedVisionProvider)
            apiKeyInput = ""
            if !invalid { model.reloadActions() }
          }.disabled(apiKeyInput.isEmpty)
          if invalid { Text("Check the key format and unlock this iPhone.") }
        }
      }
    } header: {
      Text("Standalone Vision Agent")
    } footer: {
      Text("Sends downscaled portrait screenshots (~804px JPEG) and your goal to the vision model you choose. Your API key stays in this iPhone’s device-only Keychain.")
    }
    Section {
      Picker("Provider", selection: $model.provider) {
        ForEach(ChatProvider.allCases.filter { $0 != .apple || model.available }) { provider in
          Text(provider.rawValue).tag(provider)
        }
      }.accessibilityIdentifier("chat-provider")
      if model.provider.external {
        LabeledContent("Shortcut") {
          TextField("Shortcut name", text: $model.providerShortcut)
            .textInputAutocapitalization(.words).autocorrectionDisabled()
            .multilineTextAlignment(.trailing).accessibilityLabel("Shortcut name")
        }
        Text(
          "Sign in to your AI app. In Shortcuts, make a shortcut with this name. Choose the app’s Ask action, pass Shortcut Input as the question and return the answer as text."
        )
        .font(.callout)
        Button("Create in Shortcuts", systemImage: "plus") {
          openURL(URL(string: "shortcuts://create-shortcut")!) { accepted in
            shortcutUnavailable = !accepted
          }
        }
        if shortcutUnavailable {
          Text("Install Apple Shortcuts first.").foregroundStyle(.secondary)
        }
        Button("Try a question", systemImage: "bubble.left") {
          model.input = "Why is the sky blue?"
          model.settings = false
        }.disabled(!model.input.isEmpty || model.providerShortcut.isEmpty)
      }
    } header: {
      Text("Chat and reply provider")
    } footer: {
      if model.provider.external {
        Text(
          "When OpenRouter is disconnected, this shortcut can also help plan actions after review."
        )
      } else if model.provider == .apple {
        Text("Questions stay on this iPhone.")
      } else {
        Text(
          "Choose a signed-in app through Shortcuts for chat. Phone commands work without a language model."
        )
      }
    }
  }
}

struct SystemAccessGuide: View {
  var body: some View {
    List {
      Section("One shortcut for quick access") {
        Text(
          "In Shortcuts, create a shortcut named Ask Moot. Add the Talk to Moot action and save it. Allow microphone and speech access the first time you run it."
        )
        Link("Create in Shortcuts", destination: URL(string: "shortcuts://create-shortcut")!)
      }
      Section("Floating button") {
        Text(
          "In Settings → Accessibility → Touch → AssistiveTouch, turn it on. Under Double-Tap, choose Ask Moot if listed. You can also assign Siri and say “Talk to Moot”."
        )
        Text("The floating button belongs to iOS. Moot can’t draw over another app.")
      }
      Section("Hands-free wake phrase") {
        Text(
          "In Settings → Accessibility → Vocal Shortcuts, add Ask Moot and train a phrase. Or say “Siri, talk to Moot”. Apple handles wake detection. Moot listens for one request when opened."
        )
      }
      Section("Control another app") {
        Text(
          "Use Settings → Accessibility → Voice Control. Say “Open Instagram”, “Show numbers”, then “Tap” and the number beside Search. iOS handles the tap. Check the result in Instagram."
        )
        Text(
          "For recurring tasks, use Phone → Add voice command to connect an existing shortcut with an app action. Review it before running."
        )
      }
      Section("While switching apps") {
        Text(
          "In Talk, tap + and choose Record a voice draft. Start speaking before switching apps. Return to review and send. Silence, interruption or 45 seconds ends recording. Locking can discard the draft."
        )
      }
      Section("Without a computer") {
        Text(
          "Once installed, these options work without a Mac while the app’s signing profile is valid. Only the separate supervised tests use a connected Xcode runner."
        )
      }
    }.navigationTitle("Hands-free access").navigationBarTitleDisplayMode(.inline)
  }
}
