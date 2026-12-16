import SwiftUI
import UIKit

/// Development-only integration. Only a person in Moot can explicitly pair.
/// No tokens on disk. A background task may finish a submitted operation but
/// cannot authorize a new one. Loss of focus before dispatch cancels it.
@MainActor final class CalculatorSession: ObservableObject {
  @Published private(set) var paired = false
  @Published private(set) var pairing = false
  @Published private(set) var status = ""
  private var expires = Date.distantPast
  private var client: RunnerClient?
  private var expiry: Task<Void, Never>?
  private var work: Task<Void, Never>?
  private var generation = UUID()
  private var allowance: UIBackgroundTaskIdentifier = .invalid

  var available: Bool { paired && Date() < expires && client != nil }

  func disconnect() {
    cancel()
    pairing = false
    expiry?.cancel()
    expiry = nil
    paired = false
    client = nil
    expires = .distantPast
    status = ""
  }

  func cancel() {
    generation = UUID()
    work?.cancel()
    work = nil
    pairing = false
    finishAllowance()
  }

  private func finishAllowance() {
    if allowance != .invalid {
      UIApplication.shared.endBackgroundTask(allowance)
      allowance = .invalid
    }
  }

  func pair() {
    guard UIApplication.shared.applicationState == .active else { return }
    disconnect()
    let token = generation
    pairing = true
    status = "Approve only the Moot Calculator request in the notification."
    work = Task { [weak self] in
      let trial = RunnerClient()
      do {
        _ = try await trial.pair(clientName: "Moot Calculator")
        let ping = try await trial.call("moot_ready", timeout: 6)
        guard let self, token == self.generation else { return }
        guard ping["status"]?.stringValue == "moot-1" else { throw RunnerError.notPaired }
        self.client = trial
        self.pairing = false
        self.paired = true
        self.expires = Date().addingTimeInterval(600)
        self.status = "Calculator connected for 10 minutes."
        self.expiry = Task { [weak self] in
          do { try await Task.sleep(for: .seconds(600)) } catch { return }
          self?.disconnect()
          self?.status = "Pairing expired."
        }
      } catch {
        guard let self, token == self.generation else { return }
        self.disconnect()
        self.status = "Couldn’t connect. Start Moot Trial from the Mac and approve pairing."
      }
    }
  }

  func perform(_ command: DeviceCommand, done: @escaping @MainActor (String) -> Void) {
    guard available, let client, command.app == .calculator, command.valid,
      UIApplication.shared.applicationState == .active,
      let encoded = try? JSONEncoder().encode(command)
    else { done("Return to Moot and check pairing."); return }
    cancel()
    let token = generation
    allowance = UIApplication.shared.beginBackgroundTask(withName: "Verify Calculator") { [weak self] in
      Task { @MainActor in
        guard let self, self.generation == token else { return }
        self.cancel()
        done("Time expired. Check Calculator.")
      }
    }
    work = Task { [weak self] in
      guard let self, self.generation == token else { return }
      defer { if self.generation == token { self.finishAllowance() } }
      guard self.available, UIApplication.shared.applicationState == .active else {
        done("Request cancelled."); return
      }
      do {
        let result = try await client.call("moot_calculator", [
          "operation": .string(encoded.base64EncodedString()),
          "sent": .string(String(Date().timeIntervalSince1970))
        ], timeout: 24)
        guard self.generation == token else { return }
        switch result["status"]?.stringValue {
        case "opened" where command == .show(.calculator): done("Calculator opened.")
        case "calculated" where command.arithmetic != nil:
          if let math = command.arithmetic { done("Calculator showed \(math.result).") }
        case "notClear": done("Calculator isn’t clear. I left it unchanged.")
        case "blocked": done("Check that Moot is active and the phone is unlocked.")
        default: done("I couldn’t verify the result. Check Calculator.")
        }
      } catch {
        guard self.generation == token else { return }
        switch error {
        case RunnerError.rpc: done("The helper couldn’t complete that step. Check Calculator.")
        case RunnerError.timeout: done("Verification timed out. Check Calculator before trying again.")
        default:
          self.disconnect()
          done("Couldn’t reach Moot Trial. Check pairing in Phone.")
        }
      }
    }
  }
}

struct TrialSection: View {
  @ObservedObject var session: CalculatorSession
  var body: some View {
    Section {
      if session.paired || session.pairing {
        Button(session.paired ? "Disconnect Calculator" : "Cancel pairing") { session.disconnect() }
      } else {
        Button("Pair Calculator helper") { session.pair() }
      }
      if !session.status.isEmpty { Text(session.status) }
    } header: { Text("Calculator trial") } footer: {
      Text("Start Moot Trial once from a Mac with Developer Mode enabled. Pairing lets Moot open Calculator and use its keys. Only approve a request you started. The key stays in memory.")
    }
  }
}
