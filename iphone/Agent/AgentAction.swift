import CryptoKit
import Foundation

/// Risk tier modeled after Praefectus's `SafetyClass` + read-only observations.
public enum SafetyClass: String, Codable, Sendable, Equatable, Comparable {
    case readOnly
    case reversible
    case external
    case destructive

    private var rank: Int {
        switch self {
        case .readOnly: return 0
        case .reversible: return 1
        case .external: return 2
        case .destructive: return 3
        }
    }

    public static func < (lhs: SafetyClass, rhs: SafetyClass) -> Bool {
        lhs.rank < rhs.rank
    }

    public var requiresApproval: Bool {
        self == .external || self == .destructive
    }
}

/// General 6-primitive action space (+ wait/done/askUser) for the standalone vision-action loop.
public enum AgentAction: Codable, Sendable, Equatable {
    case openApp(bundleID: String, appName: String)
    case tap(x: Double, y: Double, label: String?)
    case swipe(fromX: Double, fromY: Double, toX: Double, toY: Double, duration: Double)
    case typeText(text: String, submit: Bool)
    case pressHome
    case wait(seconds: Double)
    case done(summary: String)
    case askUser(question: String)

    public var validationError: String? {
        switch self {
        case .openApp(let bundleID, _):
            let trimmed = bundleID.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, trimmed.count <= 160,
                  trimmed.contains("."),
                  trimmed.range(of: #"^[A-Za-z0-9._-]+$"#, options: .regularExpression) != nil
            else { return "Invalid bundle identifier." }
            return nil
        case .tap(let x, let y, _):
            guard x.isFinite, y.isFinite, (0.0...1.0).contains(x), (0.0...1.0).contains(y)
            else { return "Tap coordinates out of normalized range [0, 1]." }
            return nil
        case .swipe(let fx, let fy, let tx, let ty, let duration):
            guard fx.isFinite, fy.isFinite, tx.isFinite, ty.isFinite, duration.isFinite,
                  (0.0...1.0).contains(fx), (0.0...1.0).contains(fy),
                  (0.0...1.0).contains(tx), (0.0...1.0).contains(ty),
                  (0.15...2.0).contains(duration)
            else { return "Swipe coordinates or duration out of bounds." }
            return nil
        case .typeText(let text, _):
            guard !text.isEmpty, text.count <= 500 else { return "Text must be 1...500 characters." }
            return nil
        case .pressHome:
            return nil
        case .wait(let seconds):
            guard seconds.isFinite, (0.1...5.0).contains(seconds) else { return "Wait must be 0.1...5.0 seconds." }
            return nil
        case .done(let summary):
            guard !summary.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return "Summary is empty." }
            return nil
        case .askUser(let question):
            guard !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return "Question is empty." }
            return nil
        }
    }

    public var isValid: Bool { validationError == nil }

    public var humanSummary: String {
        switch self {
        case .openApp(let bundleID, let appName):
            return appName.isEmpty ? "Open \(bundleID)" : "Open \(appName)"
        case .tap(let x, let y, let label):
            if let label, !label.isEmpty { return "Tap “\(label)”" }
            return String(format: "Tap (%.2f, %.2f)", x, y)
        case .swipe(let fx, let fy, let tx, let ty, _):
            if abs(ty - fy) >= abs(tx - fx) {
                return ty < fy ? "Scroll down" : "Scroll up"
            }
            return tx < fx ? "Swipe left" : "Swipe right"
        case .typeText(let text, let submit):
            let preview = text.count > 40 ? String(text.prefix(40)) + "…" : text
            return submit ? "Type “\(preview)” and submit" : "Type “\(preview)”"
        case .pressHome:
            return "Go to Home Screen"
        case .wait(let seconds):
            return String(format: "Wait %.1fs", seconds)
        case .done(let summary):
            return summary
        case .askUser(let question):
            return question
        }
    }

    public func canonicalHash(frameHash: String) -> String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let payload = (try? encoder.encode(self)) ?? Data()
        var material = Data()
        material.append(payload)
        material.append(contentsOf: "|".utf8)
        material.append(contentsOf: frameHash.utf8)
        return PhoneFrame.sha256Hex(material)
    }
}

public struct AgentProposal: Codable, Sendable, Equatable {
    public let action: AgentAction
    public let rationale: String
    public let predictedRisk: SafetyClass?

    public init(action: AgentAction, rationale: String = "", predictedRisk: SafetyClass? = nil) {
        self.action = action
        self.rationale = rationale
        self.predictedRisk = predictedRisk
    }
}

/// Classifies action risk without globally blocking keyboards, sheets, or menus.
/// Takes the stricter of local heuristic classification and the model's self-reported risk.
public enum RiskClassifier {
    private static let destructivePattern = #"(?i)\b(pay|buy|purchase|checkout|place\s+order|confirm\s+order|delete|erase|remove\s+account|transfer|wire|authorize|password|passcode|subscribe|uninstall|reset\s+all)\b"#
    private static let externalPattern = #"(?i)\b(send|post|publish|tweet|reply|share|call|dial|submit|sign\s+in|log\s+in|allow|confirm)\b"#

    public static func classify(_ proposal: AgentProposal) -> SafetyClass {
        let local = localRisk(for: proposal.action, rationale: proposal.rationale)
        if let modelRisk = proposal.predictedRisk {
            return max(local, modelRisk)
        }
        return local
    }

    private static func localRisk(for action: AgentAction, rationale: String) -> SafetyClass {
        switch action {
        case .wait, .done, .askUser:
            return .readOnly
        case .openApp, .swipe, .pressHome:
            return .reversible
        case .typeText(_, let submit):
            return submit ? .external : .reversible
        case .tap(_, _, let label):
            let text = [label ?? "", rationale].joined(separator: " ")
            if text.range(of: destructivePattern, options: .regularExpression) != nil {
                return .destructive
            }
            if text.range(of: externalPattern, options: .regularExpression) != nil {
                return .external
            }
            return .reversible
        }
    }
}
