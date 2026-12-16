import AVFoundation
import Speech
import SwiftUI

/// One gesture starts a finite local utterance. Discard late callbacks after
/// interruption. Raw audio is passed to the local recognizer and never stored.
@MainActor final class Voice: NSObject, ObservableObject, AVSpeechSynthesizerDelegate {
  @Published var listening = false
  @Published var interim = ""
  @Published var speaking = false
  @Published var status = ""
  private let engine = AVAudioEngine()
  var capturing: Bool { listening && tapped && engine.isRunning }
  private let speaker = AVSpeechSynthesizer()
  private var task: SFSpeechRecognitionTask?
  private var request: SFSpeechAudioBufferRecognitionRequest?
  private var debounce: Task<Void, Never>?
  private var deadline: Task<Void, Never>?
  private var tapped = false
  private var requireFinal = false
  private var generation = UUID()
  private var activeSpeech: AVSpeechUtterance?
  private let cues = InteractionSounds()
  var onText: ((String) -> Void)?
  override init() {
    super.init()
    speaker.delegate = self
    NotificationCenter.default.addObserver(
      self, selector: #selector(interrupted),
      name: AVAudioSession.interruptionNotification, object: nil)
  }
  @objc private func interrupted() {
    stop()
    status = "Audio interrupted. Tap the mic to resume."
  }
  func cue(_ sound: InteractionSounds.Cue) { cues.play(sound) }
  private func endCapture() {
    if tapped {
      engine.inputNode.removeTap(onBus: 0)
      tapped = false
    }
    if engine.isRunning { engine.stop() }
    request?.endAudio()
    request = nil
  }
  func stop() {
    generation = UUID()
    requireFinal = false
    debounce?.cancel()
    deadline?.cancel()
    endCapture()
    task?.cancel()
    task = nil
    let usingAudio = listening || speaking
    activeSpeech = nil
    speaker.stopSpeaking(at: .immediate)
    interim = ""
    listening = false
    speaking = false
    status = ""
    if usingAudio {
      try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
  }
  func finish() {
    // A pause or button tap must never approve an incomplete transcript.
    if requireFinal {
      guard listening, tapped else { return }
      endCapture()
      let token = generation
      deadline?.cancel()
      deadline = Task {
        try? await Task.sleep(for: .seconds(3))
        if !Task.isCancelled && token == generation {
          stop()
          status = "No final decision received. Try again."
        }
      }
      return
    }
    deliver()
  }
  private func deliver() {
    let value = interim.trimmingCharacters(in: .whitespacesAndNewlines)
    stop()
    cue(.muted)
    if !value.isEmpty { onText?(value) } else { status = "I didn’t hear a request." }
  }
  func toggle(requireFinal: Bool = false) {
    if listening {
      finish()
      return
    }
    stop()
    self.requireFinal = requireFinal
    listening = true
    let token = generation
    Task {
      let granted = await AVAudioApplication.requestRecordPermission()
      guard token == generation else { return }
      guard granted else {
        stop()
        status = "Allow microphone access or type a request."
        return
      }
      let auth = await withCheckedContinuation { c in
        SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0) }
      }
      guard token == generation else { return }
      guard auth == .authorized, let recognizer = SFSpeechRecognizer(locale: .current),
        recognizer.isAvailable, recognizer.supportsOnDeviceRecognition
      else {
        stop()
        status = "On-device speech is unavailable. Try typing or keyboard dictation."
        return
      }
      do {
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(
          .playAndRecord, mode: .default, options: [.defaultToSpeaker, .allowBluetoothHFP])
        try session.setActive(true)
        cue(.listening)
        try await Task.sleep(for: .milliseconds(240))
        guard token == generation else { return }
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.requiresOnDeviceRecognition = true
        req.shouldReportPartialResults = true
        req.contextualStrings = [
          "Moot", "read my note", "list tasks", "read screenshot", "stop", "run once", "cancel",
          "run shortcut", "walking directions", "translate", "now in",
        ]
        request = req
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
          stop()
          status = "No microphone input."
          return
        }
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
          req.append(buffer)
        }
        tapped = true
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
          let value = result?.bestTranscription.formattedString
          let final = result?.isFinal == true
          Task { @MainActor in
            guard let self, token == self.generation else { return }
            if error != nil && self.requireFinal {
              self.stop()
              self.status = "Couldn’t verify the decision. Try again."
              return
            }
            if let value {
              self.interim = value
              if final {
                self.deliver()
                return
              }
              self.debounce?.cancel()
              self.debounce = Task {
                try? await Task.sleep(for: .milliseconds(1050))
                if !Task.isCancelled && token == self.generation { self.finish() }
              }
            }
            if error != nil {
              self.stop()
              self.status = "Speech stopped. Please try again."
            }
          }
        }
        engine.prepare()
        try engine.start()
        deadline = Task {
          try? await Task.sleep(for: .seconds(45))
          if !Task.isCancelled && token == generation {
            stop()
            status = "Listening timed out."
          }
        }
      } catch {
        if token == generation {
          stop()
          status = "The microphone could not start."
        }
      }
    }
  }

  func speak(_ text: String, rate: Float) {
    stop()
    guard !text.isEmpty else { return }
    guard Snapshot.canReadAloud(text) else {
      status = "This may contain a private code. Review it on screen."
      return
    }
    let speech = AVSpeechUtterance(string: text)
    speech.rate = rate
    speech.voice = AVSpeechSynthesisVoice(
      language: Locale.current.identifier.replacingOccurrences(of: "_", with: "-"))
    activeSpeech = speech
    speaking = true
    speaker.speak(speech)
  }
  nonisolated func speechSynthesizer(
    _ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance
  ) {
    Task { @MainActor in
      if self.activeSpeech === utterance {
        self.activeSpeech = nil
        self.speaking = false
      }
    }
  }
}
