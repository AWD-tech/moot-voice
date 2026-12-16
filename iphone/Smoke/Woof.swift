import Foundation

/// The app's text normalizer and renderer run on Catalyst. No playback or recording.
@main struct WoofSmoke {
  private static let answer = """
    The lantern workshop has 3 tables beside the north window. Each table holds 6 glass jars, \
    so 3 × 6 = 18 jars altogether. If the morning group uses half of them, the afternoon group \
    can still make nine lanterns. Leave the extra copper wire in the shallow blue drawer under \
    the folding map, and set the finished lanterns on the wide shelf near the door.
    """

  static func main() async throws {
    checkPauses()
    let chunks = WoofText.chunks(answer)
    let expected =
      answer
      .replacingOccurrences(of: "3", with: "three")
      .replacingOccurrences(of: "6", with: "six")
      .replacingOccurrences(of: "×", with: "times")
      .replacingOccurrences(of: "=", with: "equals")
      .replacingOccurrences(of: "18", with: "eighteen")
    precondition(
      chunks.count >= 3 && chunks.joined(separator: " ") == expected,
      "Long answers must retain all words and expand arithmetic")
    precondition(chunks.allSatisfy { !$0.isEmpty && $0.utf8.count <= 125 && $0.allSatisfy(\.isASCII) })
    try await checkCancellation(chunks[0])

    // Repeat the same unfamiliar answer in both voices. Every chunk should produce
    // different PCM, including when only the voice changes.
    var unique = Set<Data>()
    for voice in ["juno", "mira"] {
      var seconds = 0.0
      for chunk in chunks {
        let wav = try await WoofRuntime.render(chunk, voice: voice)
        seconds += checkWAV(wav)
        precondition(unique.insert(wav).inserted, "Duplicate audio for distinct inputs")
      }
      precondition(seconds > 10, "Unexpectedly short reply")
      print("Passed \(voice) with \(chunks.count) chunks and \(Int(seconds)) seconds of speech.")
    }
  }

  private static func checkPauses() {
    let garden = "A purple bicycle rests by the garden gate. The morning light shines through the trees, and a bird sings in the distance."
    let friends = "Three friends are walking home together."
    precondition(
      WoofText.chunks(garden + " " + friends) == [garden, friends],
      "Keep Three with friends when a complete sentence fits")
    let opening = "The morning light shines through the tall trees beside the garden gate,"
    let closing = "and a little bird sings in the distance as three friends walk home together."
    precondition(
      WoofText.chunks(opening + " " + closing) == [opening, closing],
      "Prefer a breath at a comma within a long sentence")
    precondition(WoofText.chunks("English mixed with 日本語").isEmpty)
  }

  private static func checkCancellation(_ text: String) async throws {
    let rendering = Task.detached { try await WoofRuntime.render(text, voice: "juno") }
    try await Task.sleep(for: .milliseconds(50))
    rendering.cancel()
    do {
      _ = try await rendering.value
      preconditionFailure("A cancelled render returned playable audio")
    } catch is CancellationError {
      // Swift observed cancellation before or after the native call.
    } catch WoofRuntime.Failure.unavailable {
      // The C bridge returned no buffer after observing its cancelled token.
    }
    // A Swift cancellation check alone can discard a fully rendered WAV. Also prove
    // the native renderer itself refuses a stale token even with a valid model.
    guard
      let model = Bundle.main.url(forResource: "model", withExtension: "bin", subdirectory: "Woof")
    else { preconditionFailure("Missing Woof model") }
    let token = moot_woof_token()
    moot_woof_cancel(token)
    var count: Int32 = 0
    let ptr = moot_woof_render(token, model.path, text, "juno", &count)
    defer { moot_woof_free(ptr) }
    precondition(ptr == nil && count == 0, "Native renderer ignored cancellation")
    print("Passed cancellation. Checking fresh renders after interruption.")
  }

  private static func checkWAV(_ wav: Data) -> Double {
    precondition(wav.count > 44 && wav.count.isMultiple(of: 2))
    return wav.withUnsafeBytes { bytes in
      func field(_ offset: Int) -> Int {
        Int(UInt32(littleEndian: bytes.loadUnaligned(fromByteOffset: offset, as: UInt32.self)))
      }
      precondition(wav[0..<4].elementsEqual("RIFF".utf8) && field(4) == wav.count - 8)
      precondition(wav[8..<16].elementsEqual("WAVEfmt ".utf8) && field(16) == 16)
      precondition(field(20) == 0x0001_0001 && field(24) == 24_000 && field(28) == 48_000)
      precondition(field(32) == 0x0010_0002 && wav[36..<40].elementsEqual("data".utf8))
      precondition(field(40) == wav.count - 44)
      let samples = bytes.bindMemory(to: Int16.self).dropFirst(22)
      let seconds = Double(samples.count) / 24_000
      precondition(seconds > 0 && seconds < 30, "Empty or frame-limited audio")
      var energy = 0.0
      for sample in samples {
        let value = Double(Int16(littleEndian: sample)) / 32768
        energy += value * value
      }
      precondition(sqrt(energy / Double(samples.count)) > 0.003, "Silent speech")
      return seconds
    }
  }
}
