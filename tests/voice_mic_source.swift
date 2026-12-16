// Compiled only by voice_mic_trial.py for the explicit live microphone option.
import AVFoundation
import Foundation

@main struct MicSource {
    static func main() async throws {
        guard CommandLine.arguments.dropFirst() == ["--capture-once"],
              isatty(STDOUT_FILENO) == 0 else { exit(2) }
        guard await AVCaptureDevice.requestAccess(for: .audio) else {
            FileHandle.standardError.write(Data("No microphone access for the test runner.\n".utf8))
            exit(1)
        }
        let audio = VoiceAudio()
        try audio.start { packet in
            guard var data = try? JSONSerialization.data(withJSONObject: packet) else { return }
            data.append(10)
            try? FileHandle.standardOutput.write(contentsOf: data)
        }
        defer { audio.stop() }
        try await Task.sleep(nanoseconds: 6_000_000_000)
    }
}
