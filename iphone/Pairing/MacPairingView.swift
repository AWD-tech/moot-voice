import SwiftUI
#if os(macOS)
import AppKit
#endif

/// Embed directly in an iOS NavigationStack or the standalone Mac window.
struct MacPairingView: View {
    @Environment(\.scenePhase) private var scenePhase
    @ObservedObject var link: MacPairingLink
    @State private var draft = ""
    @AppStorage("lastTailnetPeer") private var savedPeer = ""
    @State private var tailscale = false
    @State private var address = ""
    @State private var port = ""
    #if os(macOS) || DEBUG
    @State private var usedLaunchAddress = false
    #endif

    var body: some View {
        Form {
            Section {
                Label {
                    Text(heading).font(.headline)
                } icon: {
                    Image(systemName: link.phase == .paired ? "lock.fill" : "laptopcomputer.and.iphone")
                        .foregroundStyle(Color.accentColor)
                }
                if let destination = link.tailnetDestination {
                    LabeledContent("Tailscale", value: destination).monospacedDigit()
                }
                if !link.status.isEmpty {
                    Text(link.status).foregroundStyle(.secondary)
                }
                switch link.phase {
                case .idle:
                    if link.remembered { Text("Pairing saved. Keep both devices awake and Moot running.") } else {
                    Picker("Connection", selection: $tailscale) {
                        Text("Local network").tag(false)
                        Text("Tailscale").tag(true)
                    }.pickerStyle(.segmented)
                    if tailscale {
                        Text("Use two devices on your Tailscale network. Compare both screens yourself. This connects only the Mac companion.")
                        #if os(macOS)
                        TextField("This Mac’s Tailscale IPv4", text: $address)
                        Button("Start Tailscale pairing") {
                            link.start(tailscale: true, address: address)
                        }.buttonStyle(.borderedProminent)
                        #else
                        Text("Enter the address and port shown in Moot Mac Peer. Cellular data may be used.")
                        TextField("Mac’s Tailscale IPv4", text: $address)
                            .keyboardType(.numbersAndPunctuation)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        TextField("Port", text: $port).keyboardType(.numberPad)
                        Button("Connect over Tailscale") {
                            link.start(tailscale: true, address: address, port: port)
                        }.buttonStyle(.borderedProminent)
                        #endif
                    } else {
                        #if os(macOS)
                        Text("Keep this window open. On your iPhone, tap Find a Mac.")
                        Button("Start pairing") { link.start() }
                            .buttonStyle(.borderedProminent)
                        #else
                        Text("Open Moot Mac Peer on your Mac, then click Start pairing. Use the same local network.")
                        Button("Find a Mac") { link.start() }
                            .buttonStyle(.borderedProminent)
                        #endif
                    }
                    }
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
                    Text("Until disconnected, this iPhone can ask for the name of the frontmost Mac app and add notes to this window. Disconnecting clears the notes.")
                    if case .compare = link.phase {
                        Text("If the codes differ or you didn’t start this, cancel.")
                        if !link.approved {
                            Button("The codes match") { link.confirm() }
                                .buttonStyle(.borderedProminent)
                        }
                    }
                }
            }

            if link.remembered || link.phase != .idle {
                Section {
                    Button(link.remembered ? "Disconnect and forget" : (link.phase == .paired ? "Disconnect" : "Cancel pairing"), role: .destructive) {
                        draft = ""
                        if link.remembered { link.forget() } else { link.stop() }
                    }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Mac companion")
        .onAppear {
            if link.remembered { link.resume(); return }
            #if os(macOS) || DEBUG
            let args = ProcessInfo.processInfo.arguments
            if !usedLaunchAddress, let i = args.firstIndex(of: "--pair-from-mac"), args.indices.contains(i + 3),
               let phone = TailnetAddress(args[i + 1]), let mac = TailnetAddress(args[i + 2]),
               let number = TailnetAddress.port(args[i + 3]) {
                usedLaunchAddress = true
                tailscale = true
                address = mac.text
                link.connectFromMac(phone: phone, mac: mac, port: number)
                return
            }
            if !usedLaunchAddress, let i = args.firstIndex(of: "--pair-tailscale"),
               args.indices.contains(i + 1), let target = TailnetAddress(args[i + 1]) {
                usedLaunchAddress = true
                tailscale = true
                address = target.text
                #if os(macOS)
                link.start(tailscale: true, address: address)
                #else
                guard args.indices.contains(i + 2), TailnetAddress.port(args[i + 2]) != nil else { return }
                port = args[i + 2]
                link.start(tailscale: true, address: address, port: port)
                #endif
                return
            }
            #endif
            if let peer = TailnetAddress(savedPeer) {
                tailscale = true
                address = peer.text
            }
        }
        .onChange(of: tailscale) { _, value in
            if link.phase == .idle && !link.remembered { address = value ? savedPeer : ""; port = ""; link.stop("") }
        }
        .onDisappear {
            draft = ""
            if !link.remembered { link.stop("") }
        }
        #if os(macOS)
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.willSleepNotification)) { _ in link.pause() }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.sessionDidResignActiveNotification)) { _ in link.pause() }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.didWakeNotification)) { _ in link.resume() }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.sessionDidBecomeActiveNotification)) { _ in link.resume() }
        #else
        .onChange(of: scenePhase) { _, phase in if phase == .background { draft = "" } }
        .onChange(of: link.savedNotes) { _, _ in draft = "" }
        #endif
        .onChange(of: link.phase) { _, phase in
            if phase == .paired && tailscale, let peer = TailnetAddress(address) { savedPeer = peer.text }
            // Retry with the same fields while this screen stays open. Only a
            // confirmed address is saved, and the port belongs to this listener.
            if phase == .idle { draft = "" }
            if phase == .paired { port = "" }
        }
    }

    private var heading: String {
        switch link.phase {
        case .idle: return link.remembered ? "Waiting for companion" : "Pair your iPhone and Mac"
        case .looking: return link.tailnetDestination != nil || tailscale ? "Tailscale" : "Local network"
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
