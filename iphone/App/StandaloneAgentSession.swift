import Foundation
import SwiftUI
#if os(iOS) && !targetEnvironment(macCatalyst)
import UIKit
import UserNotifications
#endif

/// Bridges `AgentLoop`'s `ApprovalGate` to Moot's SwiftUI sheet / spoken confirmation flow.
@MainActor
final class UIApprovalBridge: ApprovalGate {
    private var continuation: CheckedContinuation<Bool, Never>?
    var onPrompt: ((PendingApproval?) -> Void)?

    nonisolated func requestApproval(_ pending: PendingApproval) async -> Bool {
        await withCheckedContinuation { cont in
            Task { @MainActor [weak self] in
                guard let self else { cont.resume(returning: false); return }
                self.continuation?.resume(returning: false)
                self.continuation = cont
                self.onPrompt?(pending)
            }
        }
    }

    func resolve(approved: Bool) {
        let cont = continuation
        continuation = nil
        onPrompt?(nil)
        cont?.resume(returning: approved)
    }
}

/// Top-level standalone coordinator owning the local loopback tunnel, CoreDevice pairing/session,
/// durable at-most-once operation ledger, vision-action loop, and background task lease.
@MainActor
final class StandaloneAgentSession: ObservableObject {
    let tunnel = MootTunnelController()
    let driver = CoreDevicePhoneDriver()
    private let bonjour = PairingBonjourAdvertiser()
    private let approvalBridge = UIApprovalBridge()

    @Published private(set) var pairedPeerID: String?
    @Published private(set) var connected = false
    @Published private(set) var pairingCode: String?
    @Published private(set) var pairingStatus: String = ""
    @Published private(set) var agentStatus: AgentStatus = .idle
    @Published private(set) var steps: [AgentStepRecord] = []
    @Published var pendingApproval: PendingApproval?
    @Published private(set) var lastError: String?

    private var pairPollTask: Task<Void, Never>?
    private var runTask: Task<Void, Never>?
    #if os(iOS) && !targetEnvironment(macCatalyst)
    private var bgTaskID: UIBackgroundTaskIdentifier = .invalid
    #endif

    var isPaired: Bool { pairedPeerID != nil }
    var isReady: Bool { tunnel.state.isConnected && connected }
    var isRunning: Bool { agentStatus.isRunning }

    private let ledger: OperationLedger

    init() {
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        let ledgerURL = support?.appendingPathComponent("MootAgent/ledger.jsonl")
        self.ledger = OperationLedger(fileURL: ledgerURL)
        if let saved = CoreDevicePairingStore.load() {
            self.pairedPeerID = saved.peerID
        }
        approvalBridge.onPrompt = { [weak self] pending in
            self?.pendingApproval = pending
        }
    }

    func refreshState() async {
        await tunnel.refreshStatus()
        if let saved = CoreDevicePairingStore.load() {
            pairedPeerID = saved.peerID
        }
        connected = await driver.isInputReady
    }

    /// Step 1: Connect the embedded `/32` reflection tunnel (`10.7.1.1 <-> 10.7.0.1`).
    func connectTunnel() async {
        lastError = nil
        do {
            try await tunnel.connect(configuration: .standard)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func disconnectAll() async {
        stopAgent(reason: "Disconnected.")
        cancelPairing()
        await driver.disconnect()
        connected = false
        tunnel.disconnect()
    }

    /// Step 2: Owner-initiated iOS 27 on-device pairing via Settings -> Privacy & Security -> Developer Mode.
    func startPairing() async {
        cancelPairing()
        lastError = nil
        pairingCode = nil
        pairingStatus = "Starting on-device pairing…"
        beginBackgroundLease()
        #if os(iOS) && !targetEnvironment(macCatalyst)
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
        #endif
        do {
            let receipt = try await driver.startPairing(hostName: "Moot")
            bonjour.publish(identifier: receipt.identifier, port: receipt.port, txt: receipt.txt)
            pairingStatus = "Open Settings → Privacy & Security → Developer Mode and select Moot."
            pairPollTask = Task { [weak self] in
                guard let self else { return }
                while !Task.isCancelled {
                    let state = await self.driver.pollPairing()
                    switch state {
                    case .waiting:
                        break
                    case .connected:
                        self.pairingStatus = "iPhone connected — waiting for 6-digit code…"
                    case .code(let pin):
                        if self.pairingCode != pin {
                            self.pairingCode = pin
                            self.postPairingCodeBanner(pin)
                        }
                        self.pairingStatus = "Enter \(pin) in Settings → Developer Mode → Moot."
                    case .paired(let plist, let peerID):
                        CoreDevicePairingStore.save(plistBase64: plist, peerID: peerID)
                        self.pairedPeerID = peerID
                        self.pairingCode = nil
                        self.pairingStatus = "Paired with \(peerID)."
                        self.bonjour.stop()
                        self.endBackgroundLease()
                        await self.connectCoreDevice()
                        return
                    case .failed(let err):
                        self.lastError = err
                        self.pairingStatus = err
                        self.pairingCode = nil
                        self.bonjour.stop()
                        self.endBackgroundLease()
                        return
                    case .idle:
                        self.bonjour.stop()
                        self.endBackgroundLease()
                        return
                    }
                    try? await Task.sleep(for: .milliseconds(250))
                }
            }
        } catch {
            lastError = error.localizedDescription
            pairingStatus = error.localizedDescription
            endBackgroundLease()
        }
    }

    func cancelPairing() {
        pairPollTask?.cancel()
        pairPollTask = nil
        bonjour.stop()
        pairingCode = nil
        Task { await driver.cancelPairing() }
        endBackgroundLease()
    }

    func forgetPairing() async {
        await disconnectAll()
        CoreDevicePairingStore.clear()
        pairedPeerID = nil
        pairingStatus = "Pairing removed."
    }

    /// Step 3: Establish persistent CoreDevice RSD session over `10.7.0.1:49152` (no DisplayService video stream).
    func connectCoreDevice() async {
        lastError = nil
        if !tunnel.state.isConnected {
            await connectTunnel()
            guard tunnel.state.isConnected else { return }
        }
        guard let saved = CoreDevicePairingStore.load() else {
            lastError = CoreDeviceError.notPaired.localizedDescription
            return
        }
        do {
            try await driver.connect(plistBase64: saved.plistBase64, configuration: .standard)
            connected = true
            pairingStatus = "Standalone Phone Control ready."
        } catch {
            connected = false
            lastError = error.localizedDescription
        }
    }

    /// Runs a general natural-language goal using the 6-primitive Vision-Action loop.
    func run(goal: String, onFinished: ((String) -> Void)? = nil) {
        stopAgent(reason: "Replaced by new request.")
        lastError = nil
        steps = []
        beginBackgroundLease()

        let planner = VisionAutomationClient(
            config: { AutomationProvider.visionConfig() },
            apiKey: { AutomationProvider.readVisionKey() }
        )
        let fencer = ActionFencer(ledger: ledger)
        let loop = AgentLoop(
            driver: driver,
            planner: planner,
            fencer: fencer,
            approvalGate: approvalBridge
        )

        runTask = Task { [weak self] in
            guard let self else { return }
            let (finalStatus, finalSteps) = await loop.run(goal: goal) { [weak self] status, history in
                Task { @MainActor [weak self] in
                    self?.agentStatus = status
                    self?.steps = history
                }
            }
            self.agentStatus = finalStatus
            self.steps = finalSteps
            self.endBackgroundLease()
            onFinished?(finalStatus.displayLine)
        }
    }

    func approvePending() {
        approvalBridge.resolve(approved: true)
    }

    func denyPending() {
        approvalBridge.resolve(approved: false)
    }

    func stopAgent(reason: String = "Stopped by user.") {
        approvalBridge.resolve(approved: false)
        runTask?.cancel()
        runTask = nil
        if agentStatus.isRunning {
            agentStatus = .stopped(reason: reason)
        }
        Task { await driver.releaseAll() }
        endBackgroundLease()
    }

    func handleDeviceLocked() {
        stopAgent(reason: "Stopped because iPhone locked.")
        cancelPairing()
    }

    private func beginBackgroundLease() {
        #if os(iOS) && !targetEnvironment(macCatalyst)
        guard bgTaskID == .invalid else { return }
        bgTaskID = UIApplication.shared.beginBackgroundTask(withName: "org.mootvoice.standalone") { [weak self] in
            Task { @MainActor [weak self] in
                self?.stopAgent(reason: "Background time expired.")
                self?.cancelPairing()
            }
        }
        #endif
    }

    private func endBackgroundLease() {
        #if os(iOS) && !targetEnvironment(macCatalyst)
        guard bgTaskID != .invalid else { return }
        let id = bgTaskID
        bgTaskID = .invalid
        UIApplication.shared.endBackgroundTask(id)
        #endif
    }

    private func postPairingCodeBanner(_ pin: String) {
        #if os(iOS) && !targetEnvironment(macCatalyst)
        let content = UNMutableNotificationContent()
        content.title = "Moot Pairing Code"
        content.body = "Enter \(pin) in Developer Mode to finish pairing."
        content.sound = .default
        let req = UNNotificationRequest(identifier: "org.mootvoice.pairing.pin", content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req)
        #endif
    }
}
