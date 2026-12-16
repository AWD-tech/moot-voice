// Live-only test bridge. Reuses the app's microphone and reply player.
// Only the parent trial process gets microphone packets, through its pipe.
import AVFoundation
import Foundation
import Darwin

@main struct RoomSource {
    static func main() throws {
        guard CommandLine.arguments.dropFirst() == ["--live-room"],
              isatty(STDOUT_FILENO) == 0, isatty(STDIN_FILENO) == 0 else { exit(2) }
        guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            FileHandle.standardError.write(Data("Test runner needs microphone permission.\n".utf8))
            exit(3)
        }
        // Independent of the parent and main event loop. Never wait for a UI
        // controller to reconnect before closing the mic.
        alarm(85)
        let parent = getppid()
        let audio = VoiceAudio()
        let lock = NSLock()
        try audio.start { message in
            guard var bytes = try? JSONSerialization.data(withJSONObject: message) else { return }
            bytes.append(10)
            lock.lock()
            defer { lock.unlock() }
            do { try FileHandle.standardOutput.write(contentsOf: bytes) } catch { _exit(4) }
        }
        DispatchQueue.global().async {
            while let line = readLine() {
                guard let event = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String:Any]
                else { break }
                DispatchQueue.main.async { _ = audio.receive(event) }
            }
            DispatchQueue.main.async { audio.stop(); exit(0) }
        }
        _ = Timer.scheduledTimer(withTimeInterval: 0.4, repeats:true) { _ in
            if getppid() != parent || parent == 1 { audio.stop(); exit(4) }
        }
        RunLoop.main.run()
    }
}
