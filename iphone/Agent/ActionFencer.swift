import Foundation

public struct SessionLease: Sendable, Equatable {
    public let id: UUID
    public let issuedAt: TimeInterval
    public let expiresAt: TimeInterval

    public init(id: UUID = UUID(), issuedAt: TimeInterval = ProcessInfo.processInfo.systemUptime, ttl: TimeInterval = 15 * 60) {
        self.id = id
        self.issuedAt = issuedAt
        self.expiresAt = issuedAt + ttl
    }

    public func isValid(at now: TimeInterval) -> Bool {
        now >= issuedAt && now <= expiresAt
    }
}

public struct FencerConfiguration: Sendable, Equatable {
    public var maxObservationAge: TimeInterval
    public var perActionGrantTTL: TimeInterval
    public var allowDynamicInputForReversible: Bool
    public var strictPixelCheckForHighRisk: Bool

    public init(
        maxObservationAge: TimeInterval = 30.0,
        perActionGrantTTL: TimeInterval = 15.0,
        allowDynamicInputForReversible: Bool = true,
        strictPixelCheckForHighRisk: Bool = true
    ) {
        self.maxObservationAge = maxObservationAge
        self.perActionGrantTTL = perActionGrantTTL
        self.allowDynamicInputForReversible = allowDynamicInputForReversible
        self.strictPixelCheckForHighRisk = strictPixelCheckForHighRisk
    }
}

public struct FencedReceipt: Sendable, Equatable {
    public let operationID: UUID
    public let safetyClass: SafetyClass
    public let terminal: ActionTerminal
    public let replayed: Bool

    public var retrySafe: Bool { terminal.retrySafe }
}

/// Praefectus-inspired observation fencer: enforces session leases, observation freshness,
/// live geometry/pixel re-checks before high-risk dispatch, at-most-once ledger claims,
/// and mandatory `releaseAll()` + `outcomeUnknown` (`retrySafe == false`) after side effects begin.
public actor ActionFencer {
    public let configuration: FencerConfiguration
    public let ledger: OperationLedger

    public init(configuration: FencerConfiguration = FencerConfiguration(), ledger: OperationLedger = OperationLedger()) {
        self.configuration = configuration
        self.ledger = ledger
    }

    public func execute(
        operationID: UUID = UUID(),
        action: AgentAction,
        safetyClass: SafetyClass,
        observedFrame: PhoneFrame,
        lease: SessionLease,
        grantExpiresAt: TimeInterval,
        now: @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime },
        driver: any PhoneDriver
    ) async -> FencedReceipt {
        let current = now()
        if let err = action.validationError {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: err), replayed: false)
        }
        if Task.isCancelled {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: "Task cancelled"), replayed: false)
        }
        guard lease.isValid(at: current) else {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .expiredBeforeEffect(reason: "Session lease expired"), replayed: false)
        }
        guard current <= grantExpiresAt else {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .expiredBeforeEffect(reason: "Action grant expired"), replayed: false)
        }
        let age = current - observedFrame.capturedAt
        guard age >= 0, age <= configuration.maxObservationAge else {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .rejectedStale(reason: "Observation exceeded \(Int(configuration.maxObservationAge))s TTL"), replayed: false)
        }
        guard await driver.isInputReady else {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: "Device input not ready"), replayed: false)
        }

        // Strict pre-dispatch observation fence for high-risk actions, swipes, or strict mode.
        let needsPixelFence = (safetyClass.requiresApproval && configuration.strictPixelCheckForHighRisk) || !configuration.allowDynamicInputForReversible
        let needsGeometryFence = needsPixelFence || {
            if case .swipe = action { return true }
            return false
        }()

        if needsGeometryFence {
            do {
                let liveFrame = try await driver.captureFrame()
                if liveFrame.geometryHash != observedFrame.geometryHash {
                    return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .rejectedStale(reason: "Screen geometry changed before dispatch"), replayed: false)
                }
                if needsPixelFence && liveFrame.contentHash != observedFrame.contentHash {
                    return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .rejectedStale(reason: "Screen pixels changed before high-risk action"), replayed: false)
                }
            } catch {
                return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: "Pre-dispatch verification failed: \(error.localizedDescription)"), replayed: false)
            }
        }

        let afterCheck = now()
        if Task.isCancelled {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: "Cancelled before dispatch"), replayed: false)
        }
        guard lease.isValid(at: afterCheck), afterCheck <= grantExpiresAt else {
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .expiredBeforeEffect(reason: "Grant expired during verification"), replayed: false)
        }

        let actionHash = action.canonicalHash(frameHash: observedFrame.contentHash)
        switch await ledger.claim(operationID: operationID, actionHash: actionHash, safetyClass: safetyClass, frameHash: observedFrame.contentHash) {
        case .dispatch:
            break
        case .replayed(let prior):
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: prior, replayed: true)
        case .conflict:
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .cancelledBeforeEffect(reason: "Operation ID conflict"), replayed: false)
        case .interruptedUnknown:
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: .outcomeUnknown(reason: "Prior run crashed after claiming this operation"), replayed: true)
        }

        // Effect boundary crossed: any failure or cancellation from here MUST yield outcomeUnknown (retrySafe == false).
        do {
            switch action {
            case .openApp(let bundleID, _):
                try await driver.openApp(bundleID: bundleID)
            case .tap(let x, let y, _):
                try await driver.tap(x: x, y: y)
            case .swipe(let fx, let fy, let tx, let ty, let duration):
                try await driver.swipe(fromX: fx, fromY: fy, toX: tx, toY: ty, duration: duration)
            case .typeText(let text, let submit):
                try await driver.typeText(text, submit: submit)
            case .pressHome:
                try await driver.pressHome()
            case .wait(let seconds):
                try await Task.sleep(for: .milliseconds(Int(seconds * 1000)))
            case .done, .askUser:
                break
            }

            if Task.isCancelled {
                await driver.releaseAll()
                let terminal = ActionTerminal.outcomeUnknown(reason: "Cancelled while dispatching action")
                await ledger.recordTerminal(operationID: operationID, actionHash: actionHash, terminal: terminal)
                return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: terminal, replayed: false)
            }

            let terminal = ActionTerminal.succeeded(executedUnverified: true)
            await ledger.recordTerminal(operationID: operationID, actionHash: actionHash, terminal: terminal)
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: terminal, replayed: false)
        } catch {
            await driver.releaseAll()
            let terminal = ActionTerminal.outcomeUnknown(reason: error.localizedDescription)
            await ledger.recordTerminal(operationID: operationID, actionHash: actionHash, terminal: terminal)
            return FencedReceipt(operationID: operationID, safetyClass: safetyClass, terminal: terminal, replayed: false)
        }
    }
}
