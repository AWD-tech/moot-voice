import CryptoKit
import Foundation

/// A captured iPhone screen frame bound to a monotonic timestamp and cryptographic content/geometry hashes.
public struct PhoneFrame: Sendable, Equatable {
    public let id: UUID
    public let width: Int
    public let height: Int
    public let orientation: String
    public let capturedAt: TimeInterval
    public let pngData: Data
    public let contentHash: String
    public let geometryHash: String

    public init(
        id: UUID = UUID(),
        width: Int,
        height: Int,
        orientation: String = "portrait",
        capturedAt: TimeInterval = ProcessInfo.processInfo.systemUptime,
        pngData: Data,
        contentHash: String? = nil,
        geometryHash: String? = nil
    ) {
        self.id = id
        self.width = width
        self.height = height
        self.orientation = orientation
        self.capturedAt = capturedAt
        self.pngData = pngData
        self.contentHash = contentHash ?? Self.sha256Hex(pngData)
        self.geometryHash = geometryHash ?? Self.sha256Hex(Data("\(orientation):\(width)x\(height)".utf8))
    }

    public static func sha256Hex(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
}

/// Transport-agnostic interface for standalone iPhone screen observation and HID/AppService control.
public protocol PhoneDriver: Sendable {
    var isInputReady: Bool { get async }
    func captureFrame() async throws -> PhoneFrame
    func openApp(bundleID: String) async throws
    func tap(x: Double, y: Double) async throws
    func swipe(fromX: Double, fromY: Double, toX: Double, toY: Double, duration: Double) async throws
    func typeText(_ text: String, submit: Bool) async throws
    func pressHome() async throws
    func releaseAll() async
}

/// Deterministic in-memory mock driver for unit tests, previews, and Catalyst smoke runs.
public actor MockPhoneDriver: PhoneDriver {
    public enum RecordedCall: Equatable, Sendable {
        case captureFrame
        case openApp(String)
        case tap(Double, Double)
        case swipe(Double, Double, Double, Double, Double)
        case typeText(String, Bool)
        case pressHome
        case releaseAll
    }

    public var ready: Bool
    public var frames: [PhoneFrame]
    public var failOnNextAction: Error?
    public private(set) var calls: [RecordedCall] = []
    private var frameCursor = 0

    public init(ready: Bool = true, frames: [PhoneFrame] = []) {
        self.ready = ready
        self.frames = frames
    }

    public var isInputReady: Bool { ready }

    public func setFrames(_ newFrames: [PhoneFrame]) {
        frames = newFrames
        frameCursor = 0
    }

    public func setFailOnNextAction(_ error: Error?) {
        failOnNextAction = error
    }

    public func captureFrame() async throws -> PhoneFrame {
        calls.append(.captureFrame)
        guard !frames.isEmpty else {
            return PhoneFrame(width: 1170, height: 2532, pngData: Data("mock-frame".utf8))
        }
        let idx = min(frameCursor, frames.count - 1)
        frameCursor += 1
        return frames[idx]
    }

    public func openApp(bundleID: String) async throws {
        calls.append(.openApp(bundleID))
        if let err = failOnNextAction { failOnNextAction = nil; throw err }
    }

    public func tap(x: Double, y: Double) async throws {
        calls.append(.tap(x, y))
        if let err = failOnNextAction { failOnNextAction = nil; throw err }
    }

    public func swipe(fromX: Double, fromY: Double, toX: Double, toY: Double, duration: Double) async throws {
        calls.append(.swipe(fromX, fromY, toX, toY, duration))
        if let err = failOnNextAction { failOnNextAction = nil; throw err }
    }

    public func typeText(_ text: String, submit: Bool) async throws {
        calls.append(.typeText(text, submit))
        if let err = failOnNextAction { failOnNextAction = nil; throw err }
    }

    public func pressHome() async throws {
        calls.append(.pressHome)
        if let err = failOnNextAction { failOnNextAction = nil; throw err }
    }

    public func releaseAll() async {
        calls.append(.releaseAll)
    }
}
