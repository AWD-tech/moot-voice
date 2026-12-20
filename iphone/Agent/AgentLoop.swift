import Foundation

public struct AgentStepRecord: Codable, Sendable, Equatable, Identifiable {
    public let id: UUID
    public let index: Int
    public let action: AgentAction
    public let safetyClass: SafetyClass
    public let rationale: String
    public let outcomeSummary: String
    public let retrySafe: Bool
    public let timestamp: TimeInterval

    public init(
        id: UUID = UUID(),
        index: Int,
        action: AgentAction,
        safetyClass: SafetyClass,
        rationale: String,
        outcomeSummary: String,
        retrySafe: Bool,
        timestamp: TimeInterval = Date().timeIntervalSince1970
    ) {
        self.id = id
        self.index = index
        self.action = action
        self.safetyClass = safetyClass
        self.rationale = rationale
        self.outcomeSummary = outcomeSummary
        self.retrySafe = retrySafe
        self.timestamp = timestamp
    }
}

public struct PendingApproval: Sendable, Equatable, Identifiable {
    public let id: UUID
    public let action: AgentAction
    public let safetyClass: SafetyClass
    public let rationale: String
    public let framePNG: Data
    public let expiresAt: TimeInterval

    public init(
        id: UUID = UUID(),
        action: AgentAction,
        safetyClass: SafetyClass,
        rationale: String,
        framePNG: Data,
        expiresAt: TimeInterval
    ) {
        self.id = id
        self.action = action
        self.safetyClass = safetyClass
        self.rationale = rationale
        self.framePNG = framePNG
        self.expiresAt = expiresAt
    }
}

public enum AgentStatus: Sendable, Equatable {
    case idle
    case observing(step: Int)
    case thinking(step: Int)
    case awaitingApproval(PendingApproval)
    case acting(step: Int, description: String)
    case completed(summary: String)
    case needsUserInput(question: String)
    case stopped(reason: String)
    case failedUncertain(reason: String)

    public var isRunning: Bool {
        switch self {
        case .observing, .thinking, .awaitingApproval, .acting: return true
        default: return false
        }
    }

    public var displayLine: String {
        switch self {
        case .idle: return "Ready"
        case .observing(let step): return "Step \(step): Looking at screen…"
        case .thinking(let step): return "Step \(step): Planning next action…"
        case .awaitingApproval(let p): return "Confirm \(p.safetyClass.rawValue): \(p.action.humanSummary)"
        case .acting(let step, let desc): return "Step \(step): \(desc)"
        case .completed(let summary): return summary
        case .needsUserInput(let q): return q
        case .stopped(let reason): return reason
        case .failedUncertain(let reason): return "Stopped — verify phone screen: \(reason)"
        }
    }
}

public protocol ApprovalGate: Sendable {
    func requestApproval(_ pending: PendingApproval) async -> Bool
}

public struct AgentLoopConfiguration: Sendable, Equatable {
    public var maxSteps: Int
    public var maxConsecutiveStaleRetries: Int
    public var settleDelaySeconds: Double
    public var approvalTimeoutSeconds: Double
    public var sessionTTLSeconds: Double

    public init(
        maxSteps: Int = 20,
        maxConsecutiveStaleRetries: Int = 3,
        settleDelaySeconds: Double = 0.35,
        approvalTimeoutSeconds: Double = 30.0,
        sessionTTLSeconds: Double = 15 * 60
    ) {
        self.maxSteps = maxSteps
        self.maxConsecutiveStaleRetries = maxConsecutiveStaleRetries
        self.settleDelaySeconds = settleDelaySeconds
        self.approvalTimeoutSeconds = approvalTimeoutSeconds
        self.sessionTTLSeconds = sessionTTLSeconds
    }
}

/// General vision-action loop combining continuous fresh screenshots, 6-primitive actions,
/// risk-tiered approval gates, and Praefectus-inspired observation fencing.
public actor AgentLoop {
    public let configuration: AgentLoopConfiguration
    public let driver: any PhoneDriver
    public let planner: any VisionPlanner
    public let fencer: ActionFencer
    public let approvalGate: any ApprovalGate
    private let clock: @Sendable () -> TimeInterval

    public init(
        configuration: AgentLoopConfiguration = AgentLoopConfiguration(),
        driver: any PhoneDriver,
        planner: any VisionPlanner,
        fencer: ActionFencer = ActionFencer(),
        approvalGate: any ApprovalGate,
        clock: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }
    ) {
        self.configuration = configuration
        self.driver = driver
        self.planner = planner
        self.fencer = fencer
        self.approvalGate = approvalGate
        self.clock = clock
    }

    @discardableResult
    public func run(
        goal: String,
        onUpdate: @escaping @Sendable (AgentStatus, [AgentStepRecord]) -> Void = { _, _ in }
    ) async -> (AgentStatus, [AgentStepRecord]) {
        let trimmedGoal = goal.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmedGoal.isEmpty else {
            let status = AgentStatus.stopped(reason: "Goal was empty.")
            onUpdate(status, [])
            return (status, [])
        }

        let lease = SessionLease(issuedAt: clock(), ttl: configuration.sessionTTLSeconds)
        var history: [AgentStepRecord] = []
        var staleStreak = 0
        var step = 0

        while step < configuration.maxSteps {
            if Task.isCancelled {
                await driver.releaseAll()
                let status = AgentStatus.stopped(reason: "Stopped by user.")
                onUpdate(status, history)
                return (status, history)
            }

            let stepNumber = step + 1
            onUpdate(.observing(step: stepNumber), history)

            let frame: PhoneFrame
            do {
                frame = try await driver.captureFrame()
            } catch {
                let status = AgentStatus.stopped(reason: "Could not read screen: \(error.localizedDescription)")
                onUpdate(status, history)
                return (status, history)
            }

            if Task.isCancelled {
                let status = AgentStatus.stopped(reason: "Stopped by user.")
                onUpdate(status, history)
                return (status, history)
            }

            onUpdate(.thinking(step: stepNumber), history)
            let proposal: AgentProposal
            do {
                proposal = try await planner.nextProposal(goal: trimmedGoal, frame: frame, history: history)
            } catch is CancellationError {
                let status = AgentStatus.stopped(reason: "Stopped by user.")
                onUpdate(status, history)
                return (status, history)
            } catch {
                let status = AgentStatus.stopped(reason: "Planner stopped: \(error.localizedDescription)")
                onUpdate(status, history)
                return (status, history)
            }

            let risk = RiskClassifier.classify(proposal)

            switch proposal.action {
            case .done(let summary):
                let record = AgentStepRecord(index: stepNumber, action: proposal.action, safetyClass: .readOnly, rationale: proposal.rationale, outcomeSummary: summary, retrySafe: true)
                history.append(record)
                let status = AgentStatus.completed(summary: summary)
                onUpdate(status, history)
                return (status, history)

            case .askUser(let question):
                let record = AgentStepRecord(index: stepNumber, action: proposal.action, safetyClass: .readOnly, rationale: proposal.rationale, outcomeSummary: question, retrySafe: true)
                history.append(record)
                let status = AgentStatus.needsUserInput(question: question)
                onUpdate(status, history)
                return (status, history)

            case .wait(let seconds):
                onUpdate(.acting(step: stepNumber, description: proposal.action.humanSummary), history)
                try? await Task.sleep(for: .milliseconds(Int(seconds * 1000)))
                history.append(AgentStepRecord(index: stepNumber, action: proposal.action, safetyClass: .readOnly, rationale: proposal.rationale, outcomeSummary: "Waited", retrySafe: true))
                step += 1
                staleStreak = 0
                continue

            default:
                break
            }

            // Explicit approval gate for external & destructive actions (never silent auto-approve).
            if risk.requiresApproval {
                let pending = PendingApproval(
                    action: proposal.action,
                    safetyClass: risk,
                    rationale: proposal.rationale,
                    framePNG: frame.pngData,
                    expiresAt: clock() + configuration.approvalTimeoutSeconds
                )
                onUpdate(.awaitingApproval(pending), history)
                let approved = await approvalGate.requestApproval(pending)
                if !approved || Task.isCancelled {
                    let reason = Task.isCancelled ? "Stopped by user." : "Declined \(proposal.action.humanSummary)."
                    history.append(AgentStepRecord(index: stepNumber, action: proposal.action, safetyClass: risk, rationale: proposal.rationale, outcomeSummary: reason, retrySafe: true))
                    let status = AgentStatus.stopped(reason: reason)
                    onUpdate(status, history)
                    return (status, history)
                }
            }

            onUpdate(.acting(step: stepNumber, description: proposal.action.humanSummary), history)
            let grantExpires = clock() + fencer.configuration.perActionGrantTTL
            let receipt = await fencer.execute(
                action: proposal.action,
                safetyClass: risk,
                observedFrame: frame,
                lease: lease,
                grantExpiresAt: grantExpires,
                now: clock,
                driver: driver
            )

            history.append(AgentStepRecord(
                index: stepNumber,
                action: proposal.action,
                safetyClass: risk,
                rationale: proposal.rationale,
                outcomeSummary: receipt.terminal.summary,
                retrySafe: receipt.retrySafe
            ))

            switch receipt.terminal {
            case .succeeded:
                staleStreak = 0
                step += 1
                if configuration.settleDelaySeconds > 0 {
                    try? await Task.sleep(for: .milliseconds(Int(configuration.settleDelaySeconds * 1000)))
                }

            case .rejectedStale(let reason):
                staleStreak += 1
                if staleStreak >= configuration.maxConsecutiveStaleRetries {
                    let status = AgentStatus.stopped(reason: "Screen kept changing (\(reason)).")
                    onUpdate(status, history)
                    return (status, history)
                }
                continue

            case .cancelledBeforeEffect(let reason), .expiredBeforeEffect(let reason):
                let status = AgentStatus.stopped(reason: reason)
                onUpdate(status, history)
                return (status, history)

            case .outcomeUnknown(let reason):
                // CRITICAL Praefectus invariant: retrySafe == false -> HALT IMMEDIATELY, never auto-retry!
                let status = AgentStatus.failedUncertain(reason: reason)
                onUpdate(status, history)
                return (status, history)
            }
        }

        let status = AgentStatus.stopped(reason: "Reached \(configuration.maxSteps)-step limit.")
        onUpdate(status, history)
        return (status, history)
    }
}
