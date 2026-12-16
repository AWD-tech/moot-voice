import AVFoundation
import Speech
import os

/// Keep the audio tap alive while rotating finite on-device recognition tasks.
/// Only final results reach the command parser. No recording is written to disk.
@MainActor final class LiveMic {
  private let stream = OSAllocatedUnfairLock<SFSpeechAudioBufferRecognitionRequest?>(initialState: nil)
  private var signalCheck: Task<Void, Never>?
  private var recognition: SFSpeechRecognitionTask?
  private var silence: Task<Void, Never>?
  private var expiry: Task<Void, Never>?
  private var generation = UUID()
  private var active = false
  private var ending = false
  private let recognizer: SFSpeechRecognizer
  private let receive: (String, Bool) -> Void
  private let failed: (String) -> Void
  init(_ recognizer: SFSpeechRecognizer, receive: @escaping (String, Bool) -> Void,
       failed: @escaping (String) -> Void) {
    self.recognizer = recognizer
    self.receive = receive
    self.failed = failed
  }
  func start(_ input: AVAudioInputNode, format: AVAudioFormat) {
    active = true
    let stream = self.stream
    let signal = OSAllocatedUnfairLock(initialState: false)
    input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
      signal.withLock { found in
        if !found, buffer.frameLength > 0, let first = buffer.floatChannelData?[0] {
          found = (0..<min(128, Int(buffer.frameLength))).contains { first[$0] != 0 }
        }
      }
      stream.withLock { $0?.append(buffer) }
    }
    signalCheck = Task { [weak self] in
      do { try await Task.sleep(for: .seconds(4)) } catch { return }
      guard let self, self.active, !signal.withLock({ $0 }) else { return }
      self.failed("No microphone signal. End iPhone Mirroring or check the microphone, then try again.")
    }
    rotate()
  }
  func stop() {
    signalCheck?.cancel()
    active = false
    generation = UUID()
    expiry?.cancel()
    silence?.cancel()
    stream.withLock { $0 = nil }
    recognition?.cancel()
    recognition = nil
  }
  private func rotate() {
    guard active else { return }
    generation = UUID()
    let token = generation
    ending = false
    expiry?.cancel()
    silence?.cancel()
    recognition?.cancel()
    let request = SFSpeechAudioBufferRecognitionRequest()
    request.shouldReportPartialResults = true
    request.requiresOnDeviceRecognition = true
    request.contextualStrings = DeviceApp.allCases.map(\.rawValue) + [
      "Hey Moot", "stop listening", "pause scrolling", "scroll X", "YouTube Shorts", "next post", "open Messages"
    ]
    stream.withLock { $0 = request }
    recognition = recognizer.recognitionTask(with: request) { [weak self] result, error in
      let text = result?.bestTranscription.formattedString ?? ""
      let final = result?.isFinal == true
      let noSpeech = (error as NSError?)?.code == 1110
      Task { @MainActor in
        guard let self, self.active, self.generation == token else { return }
        if error != nil {
          if noSpeech {
            do { try await Task.sleep(for: .milliseconds(250)) } catch { return }
            if self.generation == token { self.rotate() }
          } else { self.failed("Listening stopped. Check your microphone and try again.") }
          return
        }
        if final {
          self.rotate()
          self.receive(text, true)
        } else if !self.ending && !text.isEmpty {
          self.receive(text, false)
          self.silence?.cancel()
          self.silence = Task { [weak self] in
            do { try await Task.sleep(for: .milliseconds(750)) } catch { return }
            self?.finish(token)
          }
        }
      }
    }
    expiry = Task { [weak self] in
      do { try await Task.sleep(for: .seconds(44)) } catch { return }
      self?.finish(token)
    }
  }
  private func finish(_ token: UUID) {
    guard active, !ending, token == generation else { return }
    ending = true
    stream.withLock { $0?.endAudio(); $0 = nil }
    expiry?.cancel()
    expiry = Task { [weak self] in
      do { try await Task.sleep(for: .seconds(2)) } catch { return }
      guard let self, self.generation == token else { return }
      self.rotate()
    }
  }
}
