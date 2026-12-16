import SwiftUI
#if os(macOS)
import AppKit
#endif

/// Embed directly in an iOS NavigationStack or the standalone Mac window.
struct MacPairingView: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var link = MacPairingLink()
    @State private var draft = ""

    var body: some View {
        Form {
            Section {
                Label {
                    Text(heading).font(.headline)
                } icon: {
                    Image(systemName: link.phase == .paired ? "lock.fill" : "laptopcomputer.and.iphone")
                        .foregroundStyle(Color.accentColor)
                }
                if !link.status.isEmpty {
                    Text(link.status).foregroundStyle(.secondary)
                }
                switch link.phase {
                case .idle:
                    #if os(macOS)
                    Text("Keep this window open. On your iPhone, tap Find a Mac.")
                    Button("Start pairing") { link.start() }
                        .buttonStyle(.borderedProminent)
                    #else
                    Text("Open Moot Mac Peer on your Mac, then click Start pairing. Use the same local network.")
                    Button("Find a Mac") { link.start() }
                        .buttonStyle(.borderedProminent)
                    #endif
                case .looking:
                    #if os(iOS)
                    ForEach(link.nearby) { mac in
                        Button(mac.name) { link.choose(mac) }
                    }
                    #endif
                case .connecting:
                    ProgressView()
                case .compare(let code):
                    Text(verbatim: code)
                        .font(.system(.largeTitle, design: .monospaced).weight(.semibold))
                        .minimumScaleFactor(0.7)
                        .lineLimit(1)
                        .textSelection(.disabled)
                        .accessibilityLabel(Text(code.map(String.init).joined(separator: " ")))
                case .paired: EmptyView()
                }
            }

            if link.phase == .paired {
                sessionTools
            } else {
                Section("What pairing allows") {
                    Text("For ten minutes, this iPhone can ask for the name of the frontmost Mac app and add notes to this window. Disconnecting clears the notes.")
                    if case .compare = link.phase {
                        Text("If the codes differ or you didn’t start this, cancel.")
                        if !link.approved {
                            Button("The codes match") { link.confirm() }
                                .buttonStyle(.borderedProminent)
                        }
                    }
                }
            }

            if link.phase != .idle {
                Section {
                    Button(link.phase == .paired ? "Disconnect" : "Cancel pairing", role: .destructive) {
                        draft = ""
                        link.stop()
                    }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Mac companion")
        .onDisappear {
            draft = ""
            link.stop("")
        }
        #if os(macOS)
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.willSleepNotification)) { _ in
            if link.phase != .idle { link.stop() }
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.sessionDidResignActiveNotification)) { _ in
            if link.phase != .idle { link.stop() }
        }
        #else
        .onChange(of: scenePhase) { _, phase in
            if phase == .background {
                draft = ""
                link.stop()
            }
        }
        .onChange(of: link.savedNotes) { _, _ in draft = "" }
        #endif
        .onChange(of: link.phase) { _, phase in
            if phase == .idle { draft = "" }
        }
    }

    private var heading: String {
        switch link.phase {
        case .idle: return "Pair your iPhone and Mac"
        case .looking: return "Local network"
        case .connecting: return "Connecting"
        case .compare: return "Compare both screens"
        case .paired: return "Paired"
        }
    }

    @ViewBuilder private var sessionTools: some View {
        #if os(macOS)
        Section("Temporary scratchpad") {
            if link.pad.notes.isEmpty {
                Text("Notes from your iPhone appear here.").foregroundStyle(.secondary)
            }
            ForEach(Array(link.pad.notes.enumerated()), id: \.offset) { _, note in
                Text(verbatim: note).textSelection(.enabled)
            }
        }
        #else
        Section {
            Button("Which app is in front?") { link.request(.frontmost) }
                .disabled(link.busy)
        }
        Section {
            TextField("Write a short note", text: $draft, axis: .vertical)
                .lineLimit(1...4)
                .disabled(link.busy)
            Button("Add note on Mac") {
                link.request(.append(draft))
            }
            .disabled(link.busy || !Scratchpad.valid(draft))
        } header: {
            Text("Mac scratchpad")
        } footer: {
            Text("One line per note, up to 240 characters. The scratchpad holds 12 notes and clears on disconnect.")
        }
        #endif
    }
}
