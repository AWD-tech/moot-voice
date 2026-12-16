import Foundation
import CryptoKit

/// Shared between the phone and the development helper. No screenshots or raw
/// accessibility labels go into a saved routine.
struct GestureApp: Codable, Equatable, Sendable {
  let name: String
  let bundle: String
  var valid: Bool {
    guard (1...90).contains(name.count), bundle.utf8.count <= 160,
      bundle.range(of: #"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9_-]+)+$"#, options:.regularExpression) != nil else { return false }
    let lower = bundle.lowercased()
    if lower.hasPrefix("com.apple.") {
      return DeviceApp.allCases.contains { $0.bundle == bundle }
    }
    return !lower.hasPrefix("org.mootvoice.") && !lower.hasPrefix("com.apple.test")
      && !lower.hasSuffix(".xctrunner")
  }
}

struct DemoGesture: Codable, Equatable, Sendable {
  enum Kind: String, Codable, Sendable { case tap, doubleTap, hold, drag }
  struct Point: Codable, Equatable, Sendable {
    let x, y: Double
    var valid: Bool { (0...1).contains(x) && (0...1).contains(y) }
  }
  let kind: Kind
  let start, end: Point
  let milliseconds: Int
  var valid: Bool {
    guard start.valid, end.valid else { return false }
    switch kind {
    case .tap, .doubleTap: return start == end && milliseconds == 0
    case .hold: return start == end && (400...3000).contains(milliseconds)
    case .drag: return (80...3000).contains(milliseconds) && hypot(end.x-start.x,end.y-start.y) >= 0.015
    }
  }
  var title: String {
    switch kind {
    case .tap: return "Tap"
    case .doubleTap: return "Double tap"
    case .hold: return "Hold"
    case .drag:
      if abs(end.x-start.x) > abs(end.y-start.y) { return end.x > start.x ? "Drag right" : "Drag left" }
      return end.y > start.y ? "Swipe down" : "Swipe up"
    }
  }
}

struct GestureProof: Codable, Equatable, Sendable {
  let width, height: Int
  let context: [String]
  let control: String?
  let patch: Data

  func matches(_ other: Self) -> Bool {
    guard width == other.width, height == other.height, width > 0, height > 0,
          control == other.control, patch.count == 144, other.patch.count == patch.count else { return false }
    let a = Set(context), b = Set(other.context)
    let shared = a.intersection(b).count
    let distance = zip(patch,other.patch).reduce(0) { $0 + abs(Int($1.0) - Int($1.1)) }
    // A visual target needs both a matching local patch and screen landmarks.
    // Require more evidence when there is no semantic control at the point.
    guard !a.isEmpty, shared * 4 >= max(a.count,b.count) * 3 else { return false }
    if control == nil && (shared < 2 || Int(patch.max() ?? 0) - Int(patch.min() ?? 0) < 18) { return false }
    return distance <= patch.count * (control == nil ? 6 : 13)
  }
}

struct GestureStep: Codable, Equatable, Sendable {
  let app: GestureApp
  let action: DemoGesture
  let before, after: GestureProof
  let seal: Data

  private func signature(_ key: Data) throws -> Data {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    let content = Self(app:app, action:action, before:before, after:after, seal:Data())
    let bytes = Data("moot-teach-v1/".utf8) + (try encoder.encode(content))
    return Data(HMAC<SHA256>.authenticationCode(for:bytes,using:SymmetricKey(data:key)))
  }
  func signed(_ key: Data) throws -> Self {
    Self(app:app,action:action,before:before,after:after,seal:try signature(key))
  }
  func verified(_ key: Data) -> Bool {
    app.valid && action.valid && key.count == 32 && seal.count == 32 && (try? signature(key)) == seal
  }
}

struct GestureRoutine: Identifiable, Equatable, Codable {
  let id: UUID
  let name: String
  let steps: [GestureStep]
  var valid: Bool {
    (1...72).contains(name.count) && !Self.key(name).isEmpty && (1...16).contains(steps.count)
      && steps.allSatisfy { $0.app.valid && $0.action.valid && $0.seal.count == 32 }
  }
  static func key(_ s: String) -> String {
    s.lowercased().split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
      .trimmingCharacters(in:CharacterSet(charactersIn:".!?"))
  }
}

enum GestureOperation: Codable, Sendable {
  case preview(GestureApp)
  case teach(GestureApp, UUID, DemoGesture)
  case replay(GestureStep, run: UUID, index: Int, last: Bool)
}

struct GestureReceipt: Codable, Sendable {
  let status: String
  var ticket: UUID?
  var preview: Data?
  var step: GestureStep?
}
