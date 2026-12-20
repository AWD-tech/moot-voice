import SwiftUI

struct StandaloneControlSection: View {
    @ObservedObject var session: StandaloneAgentSession

    var body: some View {
        Section {
            HStack {
                Label("Local Loopback Tunnel", systemImage: session.tunnel.state.isConnected ? "checkmark.shield.fill" : "shield")
                    .foregroundStyle(session.tunnel.state.isConnected ? .green : .primary)
                Spacer()
                if session.tunnel.state.isConnected {
                    Button("Disconnect", role: .destructive) {
                        Task { await session.disconnectAll() }
                    }.buttonStyle(.bordered).controlSize(.small)
                } else {
                    Button("Connect") {
                        Task { await session.connectTunnel() }
                    }.buttonStyle(.borderedProminent).controlSize(.small)
                }
            }

            if let pin = session.pairingCode {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Developer Mode Pairing Code").font(.subheadline.weight(.semibold))
                    Text(pin)
                        .font(.system(.largeTitle, design: .monospaced, weight: .bold))
                        .privacySensitive()
                    Text("Open Settings → Privacy & Security → Developer Mode, choose Moot, and enter this code.")
                        .font(.footnote).foregroundStyle(.secondary)
                    Button("Cancel pairing", role: .cancel) { session.cancelPairing() }
                        .buttonStyle(.bordered).controlSize(.small)
                }.padding(.vertical, 4)
            } else if session.isPaired {
                HStack {
                    Label(session.connected ? "Phone Control Ready" : "Paired (\(session.pairedPeerID ?? "iPhone"))", systemImage: session.connected ? "iphone.radiowaves.left.and.right" : "iphone")
                        .foregroundStyle(session.connected ? .green : .primary)
                    Spacer()
                    if !session.connected {
                        Button("Connect") {
                            Task { await session.connectCoreDevice() }
                        }.buttonStyle(.borderedProminent).controlSize(.small)
                    }
                }
                Button("Forget standalone pairing", role: .destructive) {
                    Task { await session.forgetPairing() }
                }
            } else {
                Button {
                    Task { await session.startPairing() }
                } label: {
                    Label("Pair this iPhone (Standalone)", systemImage: "link.badge.plus")
                }
                .disabled(!CoreDevicePhoneDriver.isNativeLinked)
            }

            if !session.pairingStatus.isEmpty {
                Text(session.pairingStatus).font(.footnote).foregroundStyle(.secondary)
            }
            if let err = session.lastError {
                Text(err).font(.footnote).foregroundStyle(.red)
            }

            if session.isRunning || !session.steps.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(session.agentStatus.displayLine).font(.subheadline.weight(.medium))
                        Spacer()
                        if session.isRunning {
                            Button("Stop", role: .destructive) { session.stopAgent() }
                                .buttonStyle(.borderedProminent).controlSize(.small)
                        }
                    }
                    ForEach(session.steps.suffix(5)) { step in
                        HStack(alignment: .top, spacing: 6) {
                            Text("\(step.index).").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(step.action.humanSummary).font(.caption.weight(.medium))
                                Text(step.outcomeSummary).font(.caption2).foregroundStyle(.secondary)
                            }
                        }
                    }
                }.padding(.vertical, 4)
            }
        } header: {
            Text("Standalone Phone Control")
        } footer: {
            Text("Controls apps directly on this iPhone using Apple CoreDevice over an embedded local VPN — no Mac or Xcode test runner needed after one-time Developer Mode pairing.")
        }
        .task { await session.refreshState() }
    }
}

struct AgentApprovalSheet: View {
    let pending: PendingApproval
    let onApprove: () -> Void
    let onDeny: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Text(pending.safetyClass == .destructive ? "DESTRUCTIVE ACTION" : "EXTERNAL ACTION")
                            .font(.caption.weight(.bold))
                            .padding(.horizontal, 10).padding(.vertical, 4)
                            .background(pending.safetyClass == .destructive ? Color.red.opacity(0.18) : Color.orange.opacity(0.18), in: Capsule())
                            .foregroundStyle(pending.safetyClass == .destructive ? .red : .orange)
                        Spacer()
                    }
                    Text(pending.action.humanSummary).font(.title2.weight(.semibold))
                    if !pending.rationale.isEmpty {
                        Text(pending.rationale).font(.body).foregroundStyle(.secondary)
                    }
                    #if canImport(UIKit)
                    if let image = UIImage(data: pending.framePNG) {
                        Image(uiImage: image)
                            .resizable().scaledToFit()
                            .clipShape(RoundedRectangle(cornerRadius: 14))
                            .frame(maxHeight: 340)
                    }
                    #endif
                    Text("Moot checks that the screen has not changed right before tapping. Nothing runs unless you approve.")
                        .font(.footnote).foregroundStyle(.secondary)
                }.padding()
            }
            .navigationTitle("Confirm Action")
            .navigationBarTitleDisplayMode(.inline)
            .safeAreaInset(edge: .bottom) {
                VStack(spacing: 10) {
                    Button("Approve Once", action: onApprove)
                        .buttonStyle(.borderedProminent)
                        .tint(pending.safetyClass == .destructive ? .red : .accentColor)
                        .controlSize(.large)
                        .frame(maxWidth: .infinity)
                    Button("Cancel", role: .cancel, action: onDeny)
                        .buttonStyle(.bordered)
                        .controlSize(.large)
                        .frame(maxWidth: .infinity)
                }.padding()
            }
        }.presentationDetents([.medium, .large])
    }
}
