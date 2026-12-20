import Foundation
import XCTest
@testable import MootAgent

private struct ScriptedPlanner: VisionPlanner {
    let proposals: [AgentProposal]
    func nextProposal(goal: String, frame: PhoneFrame, history: [AgentStepRecord]) async throws -> AgentProposal {
        let idx = min(history.count, proposals.count - 1)
        return proposals[idx]
    }
}

private struct FixedApprovalGate: ApprovalGate {
    let allow: Bool
    func requestApproval(_ pending: PendingApproval) async -> Bool { allow }
}

private struct InjectedDriverError: Error, LocalizedError {
    var errorDescription: String? { "Injected transport failure" }
}

final class MootAgentTests: XCTestCase {

    func testRiskClassificationNeverDowngradesHeuristicAndAllowsKeyboards() {
        let normalTap = AgentProposal(action: .tap(x: 0.5, y: 0.5, label: "Search"), rationale: "Focus search bar")
        XCTAssertEqual(RiskClassifier.classify(normalTap), .reversible)

        let draftType = AgentProposal(action: .typeText(text: "latte", submit: false), rationale: "Type search query")
        XCTAssertEqual(RiskClassifier.classify(draftType), .reversible)

        let submitType = AgentProposal(action: .typeText(text: "latte", submit: true), rationale: "Submit query")
        XCTAssertEqual(RiskClassifier.classify(submitType), .external)

        // Model tries to claim destructive tap is reversible -> heuristic wins!
        let payTap = AgentProposal(action: .tap(x: 0.5, y: 0.9, label: "Pay $6.45"), rationale: "Checkout", predictedRisk: .reversible)
        XCTAssertEqual(RiskClassifier.classify(payTap), .destructive)

        let sendTap = AgentProposal(action: .tap(x: 0.8, y: 0.8, label: "Send"), rationale: "Send message")
        XCTAssertEqual(RiskClassifier.classify(sendTap), .external)
    }

    func testMultiStepAutonomousHappyPath() async {
        let now: TimeInterval = 1000
        let frame = PhoneFrame(width: 1170, height: 2532, capturedAt: now, pngData: Data("frame-1".utf8))
        let driver = MockPhoneDriver(ready: true, frames: [frame])
        let planner = ScriptedPlanner(proposals: [
            AgentProposal(action: .openApp(bundleID: "com.apple.mobilenotes", appName: "Notes"), rationale: "Open Notes"),
            AgentProposal(action: .tap(x: 0.85, y: 0.92, label: "New Note"), rationale: "Create note"),
            AgentProposal(action: .typeText(text: "Milk and eggs", submit: false), rationale: "Write grocery list"),
            AgentProposal(action: .done(summary: "Created grocery note in Notes."), rationale: "Visible on screen"),
        ])

        let loop = AgentLoop(
            configuration: AgentLoopConfiguration(settleDelaySeconds: 0),
            driver: driver,
            planner: planner,
            approvalGate: FixedApprovalGate(allow: false),
            clock: { now }
        )

        let (status, history) = await loop.run(goal: "Open Notes and write Milk and eggs")
        XCTAssertEqual(status, .completed(summary: "Created grocery note in Notes."))
        XCTAssertEqual(history.count, 4)

        let calls = await driver.calls
        XCTAssertTrue(calls.contains(.openApp("com.apple.mobilenotes")))
        XCTAssertTrue(calls.contains(.tap(0.85, 0.92)))
        XCTAssertTrue(calls.contains(.typeText("Milk and eggs", false)))
    }

    func testApprovalGateBlocksDestructiveActionWhenDeclinedAndAllowsWhenApproved() async {
        let now: TimeInterval = 2000
        let frame = PhoneFrame(width: 1170, height: 2532, capturedAt: now, pngData: Data("checkout".utf8))
        let driver = MockPhoneDriver(ready: true, frames: [frame])
        let planner = ScriptedPlanner(proposals: [
            AgentProposal(action: .tap(x: 0.5, y: 0.9, label: "Place Order"), rationale: "Buy coffee"),
            AgentProposal(action: .done(summary: "Ordered"), rationale: "Done"),
        ])

        let deniedLoop = AgentLoop(
            configuration: AgentLoopConfiguration(settleDelaySeconds: 0),
            driver: driver,
            planner: planner,
            approvalGate: FixedApprovalGate(allow: false),
            clock: { now }
        )
        let (deniedStatus, _) = await deniedLoop.run(goal: "Order coffee")
        if case .stopped(let reason) = deniedStatus {
            XCTAssertTrue(reason.contains("Declined"))
        } else {
            XCTFail("Expected stopped status when user declines destructive tap")
        }
        let callsAfterDeny = await driver.calls
        XCTAssertFalse(callsAfterDeny.contains(.tap(0.5, 0.9)))

        let approvedLoop = AgentLoop(
            configuration: AgentLoopConfiguration(settleDelaySeconds: 0),
            driver: driver,
            planner: planner,
            approvalGate: FixedApprovalGate(allow: true),
            clock: { now }
        )
        let (approvedStatus, _) = await approvedLoop.run(goal: "Order coffee")
        XCTAssertEqual(approvedStatus, .completed(summary: "Ordered"))
        let callsAfterApprove = await driver.calls
        XCTAssertTrue(callsAfterApprove.contains(.tap(0.5, 0.9)))
    }

    func testStrictPixelFenceRejectsChangedScreenBeforeDestructiveTap() async {
        let now: TimeInterval = 3000
        let observed = PhoneFrame(width: 1170, height: 2532, capturedAt: now, pngData: Data("before-pixels".utf8))
        let changed = PhoneFrame(width: 1170, height: 2532, capturedAt: now + 1, pngData: Data("after-pixels".utf8))
        let driver = MockPhoneDriver(ready: true, frames: [changed])
        let fencer = ActionFencer()
        let lease = SessionLease(issuedAt: now)

        let receipt = await fencer.execute(
            action: .tap(x: 0.5, y: 0.9, label: "Delete"),
            safetyClass: .destructive,
            observedFrame: observed,
            lease: lease,
            grantExpiresAt: now + 15,
            now: { now + 1 },
            driver: driver
        )
        if case .rejectedStale = receipt.terminal {
            XCTAssertTrue(receipt.retrySafe)
        } else {
            XCTFail("Expected rejectedStale on pixel mismatch")
        }
        let calls = await driver.calls
        XCTAssertFalse(calls.contains(.tap(0.5, 0.9)))
    }

    func testStaleObservationOver30SecondsRejected() async {
        let now: TimeInterval = 4000
        let oldFrame = PhoneFrame(width: 1170, height: 2532, capturedAt: now - 31, pngData: Data("old".utf8))
        let driver = MockPhoneDriver(ready: true, frames: [oldFrame])
        let fencer = ActionFencer()
        let lease = SessionLease(issuedAt: now - 40)

        let receipt = await fencer.execute(
            action: .tap(x: 0.5, y: 0.5, label: "Button"),
            safetyClass: .reversible,
            observedFrame: oldFrame,
            lease: lease,
            grantExpiresAt: now + 15,
            now: { now },
            driver: driver
        )
        if case .rejectedStale = receipt.terminal {
            XCTAssertTrue(receipt.retrySafe)
        } else {
            XCTFail("Expected rejectedStale for >30s observation")
        }
    }

    func testMidFlightErrorTriggersReleaseAllOutcomeUnknownAndHaltsLoop() async {
        let now: TimeInterval = 5000
        let frame = PhoneFrame(width: 1170, height: 2532, capturedAt: now, pngData: Data("live".utf8))
        let driver = MockPhoneDriver(ready: true, frames: [frame])
        await driver.setFailOnNextAction(InjectedDriverError())

        let planner = ScriptedPlanner(proposals: [
            AgentProposal(action: .tap(x: 0.5, y: 0.5, label: "Next"), rationale: "Tap Next"),
            AgentProposal(action: .done(summary: "Should never run"), rationale: "Never"),
        ])

        let loop = AgentLoop(
            configuration: AgentLoopConfiguration(settleDelaySeconds: 0),
            driver: driver,
            planner: planner,
            approvalGate: FixedApprovalGate(allow: true),
            clock: { now }
        )

        let (status, history) = await loop.run(goal: "Tap Next")
        if case .failedUncertain = status {
            // Expected halt on outcomeUnknown!
        } else {
            XCTFail("Expected failedUncertain, got \(status)")
        }
        XCTAssertEqual(history.count, 1)
        XCTAssertFalse(history[0].retrySafe)
        let calls = await driver.calls
        XCTAssertTrue(calls.contains(.releaseAll))
    }

    func testDurableLedgerReplayConflictAndCrashRecovery() async throws {
        let tempDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let ledgerURL = tempDir.appendingPathComponent("ledger.jsonl")
        defer { try? FileManager.default.removeItem(at: tempDir) }

        let op1 = UUID()
        let op2 = UUID()

        do {
            let ledger = OperationLedger(fileURL: ledgerURL)
            let d1 = await ledger.claim(operationID: op1, actionHash: "hash-a", safetyClass: .reversible, frameHash: "f1")
            XCTAssertEqual(d1, .dispatch)
            await ledger.recordTerminal(operationID: op1, actionHash: "hash-a", terminal: .succeeded(executedUnverified: true))

            let conflict = await ledger.claim(operationID: op1, actionHash: "hash-different", safetyClass: .reversible, frameHash: "f1")
            XCTAssertEqual(conflict, .conflict)

            // Claim op2 without writing a terminal (simulates crash mid-action).
            let d2 = await ledger.claim(operationID: op2, actionHash: "hash-b", safetyClass: .external, frameHash: "f2")
            XCTAssertEqual(d2, .dispatch)
        }

        // Reload ledger from disk.
        let reloaded = OperationLedger(fileURL: ledgerURL)
        let replay1 = await reloaded.claim(operationID: op1, actionHash: "hash-a", safetyClass: .reversible, frameHash: "f1")
        XCTAssertEqual(replay1, .replayed(.succeeded(executedUnverified: true)))

        let crash2 = await reloaded.claim(operationID: op2, actionHash: "hash-b", safetyClass: .external, frameHash: "f2")
        XCTAssertEqual(crash2, .interruptedUnknown)
    }

    func testVisionResponseParserHandlesAllPrimitivesAndCodeFences() throws {
        let fenced = """
        ```json
        {"type":"tap","x":0.42,"y":0.73,"label":"Submit","risk":"external","rationale":"Submit form"}
        ```
        """
        let p1 = try VisionResponseParser.parse(fenced)
        XCTAssertEqual(p1.action, .tap(x: 0.42, y: 0.73, label: "Submit"))
        XCTAssertEqual(p1.predictedRisk, .external)

        let open = try VisionResponseParser.parse(#"{"type":"open_app","bundle_id":"com.spotify.client","app_name":"Spotify"}"#)
        XCTAssertEqual(open.action, .openApp(bundleID: "com.spotify.client", appName: "Spotify"))

        let type = try VisionResponseParser.parse(#"{"type":"type_text","text":"hello world","submit":true}"#)
        XCTAssertEqual(type.action, .typeText(text: "hello world", submit: true))

        let home = try VisionResponseParser.parse(#"{"type":"press_home"}"#)
        XCTAssertEqual(home.action, .pressHome)

        let swipe = try VisionResponseParser.parse(#"{"type":"swipe","from_x":0.5,"from_y":0.8,"to_x":0.5,"to_y":0.2,"duration":0.35}"#)
        XCTAssertEqual(swipe.action, .swipe(fromX: 0.5, fromY: 0.8, toX: 0.5, toY: 0.2, duration: 0.35))

        let done = try VisionResponseParser.parse(#"{"type":"done","summary":"All set"}"#)
        XCTAssertEqual(done.action, .done(summary: "All set"))

        XCTAssertThrowsError(try VisionResponseParser.parse(#"{"type":"tap","x":1.5,"y":0.5}"#))
        XCTAssertThrowsError(try VisionResponseParser.parse("not json"))
    }
}
