import SwiftUI

@main struct PadApp: App {
  @State private var note = ""
  @State private var checked = ProcessInfo.processInfo.arguments.contains("-startChecked")
  @State private var detail = false
  @FocusState private var focused: Bool
  var body: some Scene {
    WindowGroup {
      NavigationStack {
        ScrollView {
          VStack(alignment: .leading, spacing: 20) {
            Text("Field notes").font(.largeTitle.bold()).accessibilityIdentifier("heading")
            Text("Disposable practice page").foregroundStyle(.secondary)
            Toggle("Reviewed", isOn: $checked).accessibilityIdentifier("reviewed")
            TextField("Practice note", text: $note)
              .textFieldStyle(.roundedBorder).autocorrectionDisabled().textInputAutocapitalization(
                .never
              )
              .focused($focused).accessibilityIdentifier("note")
            Text(focused ? "Editing" : "Idle").accessibilityIdentifier("focus")
            if !note.isEmpty { Text(note).accessibilityIdentifier("readback") }
            Button("Open details") { detail = true }.accessibilityIdentifier("details")
            ForEach(1...10, id: \.self) { i in Text("Sample \(i)").frame(height: 55) }
            Text("End of notes").accessibilityIdentifier("end")
          }.padding(24)
        }.accessibilityIdentifier("paper")
          .navigationTitle("Moot Pad").navigationBarTitleDisplayMode(.inline)
          .navigationDestination(isPresented: $detail) {
            Text("Sample details").accessibilityIdentifier("detailHeading")
          }
      }
    }
  }
}
