import Foundation

enum WoofRuntime {
  enum Failure: Error { case unavailable }
  static func render(_ text: String, voice: String) async throws -> Data {
    guard let file = Bundle.main.url(forResource: "model", withExtension: "bin", subdirectory: "Woof")
    else { throw Failure.unavailable }
    try Task.checkCancellation()
    let token = moot_woof_token()
    return try await withTaskCancellationHandler {
      let result = try await Task.detached(priority: .userInitiated) {
        var n: Int32 = 0
        guard let ptr = moot_woof_render(token, file.path, text, voice, &n) else { throw Failure.unavailable }
        defer { moot_woof_free(ptr) }
        let size = UInt32(n)*2
        var wav = Data(capacity: Int(size)+44)
        func field(_ value: UInt32) {
          var n = value.littleEndian
          withUnsafeBytes(of: &n) { wav.append(contentsOf: $0) }
        }
        wav.append(contentsOf: "RIFF".utf8)
        field(36+size)
        wav.append(contentsOf: "WAVEfmt ".utf8)
        field(16); field(0x00010001); field(24000); field(48000); field(0x00100002)
        wav.append(contentsOf: "data".utf8)
        field(size)
        let samples = UnsafeBufferPointer(start: ptr, count: Int(n)).map { Int16(($0 * 32767).rounded()).littleEndian }
        samples.withUnsafeBytes { wav.append(contentsOf: $0) }
        return wav
      }.value
      try Task.checkCancellation()
      return result
    } onCancel: { moot_woof_cancel(token) }
  }
}
