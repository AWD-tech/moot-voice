import Foundation

/// Terminal state of a claimed operation in Moot's Praefectus-inspired at-most-once ledger.
public enum ActionTerminal: Codable, Sendable, Equatable {
    case succeeded(executedUnverified: Bool)
    case rejectedStale(reason: String)
    case cancelledBeforeEffect(reason: String)
    case expiredBeforeEffect(reason: String)
    case outcomeUnknown(reason: String)

    /// True only when no externally visible side effect could have started.
    public var retrySafe: Bool {
        switch self {
        case .rejectedStale, .cancelledBeforeEffect, .expiredBeforeEffect:
            return true
        case .succeeded, .outcomeUnknown:
            return false
        }
    }

    public var summary: String {
        switch self {
        case .succeeded(let unverified):
            return unverified ? "Dispatched (unverified)" : "Verified"
        case .rejectedStale(let reason):
            return "Stale screen: \(reason)"
        case .cancelledBeforeEffect(let reason):
            return "Cancelled before action: \(reason)"
        case .expiredBeforeEffect(let reason):
            return "Expired before action: \(reason)"
        case .outcomeUnknown(let reason):
            return "Outcome unknown (verify screen before retrying): \(reason)"
        }
    }
}

public enum ClaimDecision: Equatable, Sendable {
    case dispatch
    case replayed(ActionTerminal)
    case conflict
    case interruptedUnknown
}

private struct LedgerRecord: Codable {
    enum Kind: String, Codable { case claim, terminal }
    let kind: Kind
    let operationID: UUID
    let actionHash: String
    let safetyClass: SafetyClass?
    let frameHash: String?
    let terminal: ActionTerminal?
    let recordedAt: TimeInterval
}

/// Durable append-only JSONL (or in-memory) at-most-once ledger preventing silent double-execution
/// and preserving crash-interrupted claims as `outcomeUnknown` (`retrySafe == false`).
public actor OperationLedger {
    private struct Entry {
        let actionHash: String
        var terminal: ActionTerminal?
    }

    private let fileURL: URL?
    private var entries: [UUID: Entry] = [:]

    public init(fileURL: URL? = nil) {
        self.fileURL = fileURL
        if let fileURL, let data = try? Data(contentsOf: fileURL) {
            let decoder = JSONDecoder()
            for line in data.split(separator: UInt8(ascii: "\n")) where !line.isEmpty {
                guard let record = try? decoder.decode(LedgerRecord.self, from: Data(line)) else { continue }
                switch record.kind {
                case .claim:
                    if entries[record.operationID] == nil {
                        entries[record.operationID] = Entry(actionHash: record.actionHash, terminal: nil)
                    }
                case .terminal:
                    if var existing = entries[record.operationID], existing.actionHash == record.actionHash {
                        existing.terminal = record.terminal
                        entries[record.operationID] = existing
                    } else {
                        entries[record.operationID] = Entry(actionHash: record.actionHash, terminal: record.terminal)
                    }
                }
            }
        }
    }

    public func claim(
        operationID: UUID,
        actionHash: String,
        safetyClass: SafetyClass,
        frameHash: String,
        now: TimeInterval = Date().timeIntervalSince1970
    ) -> ClaimDecision {
        if let existing = entries[operationID] {
            guard existing.actionHash == actionHash else { return .conflict }
            if let terminal = existing.terminal { return .replayed(terminal) }
            return .interruptedUnknown
        }
        entries[operationID] = Entry(actionHash: actionHash, terminal: nil)
        append(LedgerRecord(
            kind: .claim,
            operationID: operationID,
            actionHash: actionHash,
            safetyClass: safetyClass,
            frameHash: frameHash,
            terminal: nil,
            recordedAt: now
        ))
        return .dispatch
    }

    public func recordTerminal(
        operationID: UUID,
        actionHash: String,
        terminal: ActionTerminal,
        now: TimeInterval = Date().timeIntervalSince1970
    ) {
        if var existing = entries[operationID], existing.actionHash == actionHash {
            existing.terminal = terminal
            entries[operationID] = existing
        } else {
            entries[operationID] = Entry(actionHash: actionHash, terminal: terminal)
        }
        append(LedgerRecord(
            kind: .terminal,
            operationID: operationID,
            actionHash: actionHash,
            safetyClass: nil,
            frameHash: nil,
            terminal: terminal,
            recordedAt: now
        ))
    }

    private func append(_ record: LedgerRecord) {
        guard let fileURL else { return }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        guard var bytes = try? encoder.encode(record) else { return }
        bytes.append(UInt8(ascii: "\n"))
        let fm = FileManager.default
        try? fm.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        if !fm.fileExists(atPath: fileURL.path) {
            fm.createFile(atPath: fileURL.path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
        }
        if let handle = try? FileHandle(forWritingTo: fileURL) {
            defer { try? handle.close() }
            _ = try? handle.seekToEnd()
            try? handle.write(contentsOf: bytes)
            try? handle.synchronize()
        }
    }
}
