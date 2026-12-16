import AVFoundation
import Speech
import Synchronization
import SwiftUI

enum ReplyVoice: String, CaseIterable {
  case juno = "Juno", mira = "Mira"

  private static let phrases: [String: String] = {
    guard let url = Bundle.main.url(forResource: "manifest", withExtension: "json", subdirectory: "Woof"),
      let data = try? Data(contentsOf: url)
    else { return [:] }
    return (try? JSONDecoder().decode([String: String].self, from: data)) ?? [:]
  }()

  func clipURL(for text: String) -> URL? {
    guard let name = Self.phrases[text] else { return nil }
    return Bundle.main.url(forResource: name, withExtension: "wav", subdirectory: "Woof/\(rawValue)")
  }
}

enum WoofText {
  private static let limit = 125

  /// Normalize on-device before splitting so expanded numbers count toward the model's byte limit.
  static func chunks(_ text: String) -> [String] {
    let english = Locale(identifier: "en_US")
    let numbers = NumberFormatter()
    numbers.locale = english
    numbers.numberStyle = .spellOut
    let digits = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    func readDigits(_ value: Substring) -> String {
      value.compactMap { $0.wholeNumberValue.map { digits[$0] } }.joined(separator: " ")
    }
    let folded = text.folding(options: [.diacriticInsensitive, .widthInsensitive], locale: english)
      .replacingOccurrences(
        of: #"([$€£])([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)"#, with: "$2 $1", options: .regularExpression)
      .replacingOccurrences(
        of: #"(?<=[0-9])\s*[xX]\s*(?=[0-9])"#, with: " times ", options: .regularExpression)
      .replacingOccurrences(of: #"-(?=\s*[0-9])"#, with: " minus ", options: .regularExpression)
    let expanded = folded.replacing(#/[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?/#) { match in
      let parts = match.0.replacingOccurrences(of: ",", with: "").split(separator: ".")
      let whole = parts[0]
      let words: String
      if let n = Int(whole), whole.count == 1 || whole.first != "0",
        let spelled = numbers.string(from: NSNumber(value: n))
      {
        words = spelled
      } else {
        words = readDigits(whole)
      }
      let before = folded[..<match.range.lowerBound].last?.isLetter == true ? " " : ""
      let after = folded[match.range.upperBound...].first?.isLetter == true ? " " : ""
      return before + words + (parts.count == 2 ? " point " + readDigits(parts[1]) : "") + after
    }

    var plain = ""
    for c in expanded {
      switch c {
      case "’", "‘", "`": plain += "'"
      case "“", "”": plain += "\""
      case "–", "—", "•": plain += ", "
      case "…": plain += ". "
      case "+", "➕": plain += " plus "
      case "−", "➖": plain += " minus "
      case "×", "*", "✖": plain += " times "
      case "÷", "/", "➗": plain += " divided by "
      case "^": plain += " to the power of "
      case "=": plain += " equals "
      case "≠": plain += " does not equal "
      case "<": plain += " less than "
      case ">": plain += " greater than "
      case "≤": plain += " less than or equal to "
      case "≥": plain += " greater than or equal to "
      case "%": plain += " percent "
      case "&": plain += " and "
      case "@": plain += " at "
      case "$": plain += " dollars "
      case "€": plain += " euros "
      case "£": plain += " pounds "
      default:
        if c.isASCII && (c.isLetter || ".,!?;:'\"-()#".contains(c)) {
          plain.append(c)
        } else if c.isLetter || c.isNumber {
          // Avoid reading only part of a review containing an unsupported script.
          return []
        } else {
          plain += " "
        }
      }
    }
    guard plain.contains(where: \.isLetter) else { return [] }
    let clean = plain
      .replacingOccurrences(of: #" +([.,!?;:)])"#, with: "$1", options: .regularExpression)
      .replacingOccurrences(of: #"([.!?]),"#, with: "$1", options: .regularExpression)
    var words = clean.split(separator: " ")
    var result = [String]()
    var start = 0
    while start < words.count {
      // Only cut inside a token if that token alone exceeds the model's limit.
      if words[start].utf8.count > limit {
        result.append(String(words[start].prefix(limit)))
        words[start] = words[start].dropFirst(limit)
        continue
      }
      var end = start
      var length = 0
      var sentence: Int?
      var breath: Int?
      while end < words.count {
        let word = words[end]
        length += word.utf8.count + (end == start ? 0 : 1)
        guard length <= limit else { break }
        end += 1
        if let last = word.last(where: { !"\"')".contains($0) }) {
          if ".!?".contains(last) { sentence = end }
          if ",;:".contains(last) { breath = end }
        }
      }
      // Keep complete sentences together. For long ones prefer a clause over a mid-phrase pause.
      let cut = end == words.count ? end : (sentence ?? breath ?? end)
      result.append(words[start..<cut].joined(separator: " "))
      start = cut
    }
    return result
  }
}

/// One gesture starts a finite local utterance. Discard late callbacks after
/// interruption. Raw audio is passed to the local recognizer and never stored.
@MainActor final class Voice: NSObject, ObservableObject, AVAudioPlayerDelegate {
  @Published var listening = false
  @Published var interim = ""
  @AppStorage("replyVoice") var replyVoice = ReplyVoice.juno
  @Published private(set) var speakingVoice: ReplyVoice?
  var speaking: Bool { speakingVoice != nil }
  @Published var status = ""
  private let engine = AVAudioEngine()
  #if os(iOS) && !targetEnvironment(macCatalyst)
    private let listeningActivity = ListeningActivity()
  #endif
  var capturing: Bool { listening && tapped && engine.isRunning }
  private var task: SFSpeechRecognitionTask?
  private var request: SFSpeechAudioBufferRecognitionRequest?
  private var debounce: Task<Void, Never>?
  private var deadline: Task<Void, Never>?
  private var inputCheck: Task<Void, Never>?
  private var liveMic: LiveMic?
  private var tapped = false
  private var requireFinal = false
  private var generation = UUID()
  @Published private var activeClip: AVAudioPlayer?
  var preparingSpeech: Bool { speaking && activeClip == nil }
  private var playback: Task<Void, Never>?
  private var waitingForClip: CheckedContinuation<Void, Never>?
  private let cues = InteractionSounds()
  private var interruption: NSObjectProtocol?
  var onText: ((String) -> Void)?

  deinit {
    if let interruption { NotificationCenter.default.removeObserver(interruption) }
  }

  private func observeInterruptions() {
    // Scope delivery to one turn. An old notification can already be waiting
    // on the main queue when the user starts a new recording or reply.
    let token = generation
    interruption = NotificationCenter.default.addObserver(
      forName: AVAudioSession.interruptionNotification, object: nil, queue: .main
    ) { [weak self] notice in
      guard let type = notice.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt,
        type == AVAudioSession.InterruptionType.began.rawValue else { return }
      MainActor.assumeIsolated {
        guard let self, self.generation == token, self.listening || self.speaking else { return }
        let recording = self.listening
        self.stop()
        self.status = recording ? "Recording interrupted. Tap the mic to try again."
          : "Playback interrupted. Read the reply on screen."
      }
    }
  }
  func cue(_ sound: InteractionSounds.Cue) { cues.play(sound) }
  private func endCapture() {
    liveMic?.stop()
    liveMic = nil
    inputCheck?.cancel()
    inputCheck = nil
    if tapped {
      engine.inputNode.removeTap(onBus: 0)
      tapped = false
    }
    if engine.isRunning { engine.stop() }
    #if os(iOS) && !targetEnvironment(macCatalyst)
      listeningActivity.stop()
    #endif
    request?.endAudio()
    request = nil
  }
  func stop() {
    generation = UUID()
    if let interruption {
      NotificationCenter.default.removeObserver(interruption)
      self.interruption = nil
    }
    requireFinal = false
    debounce?.cancel()
    deadline?.cancel()
    endCapture()
    task?.cancel()
    task = nil
    let usingAudio = listening || speaking
    playback?.cancel()
    playback = nil
    activeClip?.delegate = nil
    activeClip?.stop()
    releaseClip()
    interim = ""
    listening = false
    speakingVoice = nil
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
  private func availableRecognizer() -> SFSpeechRecognizer? {
    let order = SpokenCommand.locales(preferred: Locale.preferredLanguages,
      current: Locale.current.identifier, supported: SFSpeechRecognizer.supportedLocales().map(\.identifier))
    for identifier in order {
      if let recognizer = SFSpeechRecognizer(locale: Locale(identifier: identifier)),
        recognizer.isAvailable, recognizer.supportsOnDeviceRecognition { return recognizer }
    }
    return nil
  }
  func toggle(requireFinal: Bool = false, continuous: Bool = false, command: Bool = false) {
    if listening {
      finish()
      return
    }
    stop()
    self.requireFinal = requireFinal || command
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
      guard auth == .authorized, let recognizer = availableRecognizer()
      else {
        stop()
        status = "On-device speech is unavailable. Try typing or keyboard dictation."
        return
      }
      do {
        let session = AVAudioSession.sharedInstance()
        observeInterruptions()
        try session.setCategory(
          .playAndRecord, mode: .default, options: continuous ? [.defaultToSpeaker, .allowBluetoothHFP, .mixWithOthers] : [.defaultToSpeaker, .allowBluetoothHFP])
        try session.setActive(true)
        if !continuous { cue(.listening) }
        try await Task.sleep(for: .milliseconds(240))
        guard token == generation else { return }
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.requiresOnDeviceRecognition = true
        req.shouldReportPartialResults = true
        req.contextualStrings = [
          "Moot", "Hey Moot", "Instagram", "YouTube", "Pinterest", "GitHub", "Reddit",
          "Discord", "Twitch", "stop listening", "read my note", "list tasks", "read screenshot", "stop", "run once", "cancel",
          "run shortcut", "walking directions", "translate", "now in",
        ]
        if command || continuous {
          req.contextualStrings += DeviceApp.allCases.map(\.rawValue) + ["YouTube Shorts", "Scroll X", "Doomscroll"]
        }
        request = req
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
          stop()
          status = "No microphone input."
          return
        }
        // A running engine alone is insufficient. During iPhone Mirroring,
        // iOS can block the microphone while leaving the engine running.
        let receivedSignal = Atomic<Bool>(false)
        if continuous {
          let session = LiveMic(recognizer, receive: { [weak self] text, final in
            guard let self, token == self.generation else { return }
            self.interim = final ? "" : text
            if final && !text.isEmpty { self.onText?(text) }
          }, failed: { [weak self] reason in
            guard let self, token == self.generation else { return }
            self.stop()
            self.status = reason
          })
          liveMic = session
          session.start(input, format: format)
          tapped = true
          engine.prepare()
          try engine.start()
          return
        }
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
          if !receivedSignal.load(ordering: .relaxed), buffer.frameLength > 0 {
            let first = buffer.floatChannelData?[0]
            if first == nil || (0..<min(128, Int(buffer.frameLength))).contains(where: { first?[$0] != 0 }) {
              receivedSignal.store(true, ordering: .relaxed)
            }
          }
          req.append(buffer)
        }
        tapped = true
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
          let final = result?.isFinal == true
          let value = result.map { recognition in
            let raw = recognition.bestTranscription.formattedString
            guard final, command || continuous else { return raw }
            return SpokenCommand.best(raw, alternatives: recognition.transcriptions.prefix(5).map(\.formattedString))
          }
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
        inputCheck = Task { [weak self] in
          do { try await Task.sleep(for: .seconds(4)) } catch { return }
          guard let self, self.generation == token, self.tapped, self.interim.isEmpty,
                !receivedSignal.load(ordering: .relaxed) else { return }
          self.stop()
          self.status = "No microphone signal. End iPhone Mirroring or check the microphone, then try again."
        }
        #if os(iOS) && !targetEnvironment(macCatalyst)
          listeningActivity.start()
        #endif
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
    let voice = replyVoice
    let token = generation
    speakingVoice = voice
    observeInterruptions()
    playback = Task { [weak self] in
      do {
        try Task.checkCancellation()
        if let url = voice.clipURL(for: text), let clip = try? AVAudioPlayer(contentsOf: url) {
          try self?.play(clip, rate: rate)
        } else {
          try await Self.render(text, voice: voice) { [weak self] data in
            // The next WAV can render while this one plays. Never queue the entire reply.
            guard let self else { throw CancellationError() }
            try await self.waitForClip(token)
            try self.play(AVAudioPlayer(data: data), rate: rate)
          }
        }
        try await self?.waitForClip(token)
        if self?.generation == token { self?.stop() }
      } catch {
        guard let self, self.generation == token else { return }
        self.stop()
        switch error {
        case PlaybackError.unsupported:
          self.status = "Woof can read English text only. Review this reply on screen."
        case PlaybackError.audio:
          self.status = "Woof audio couldn’t play. Read the reply on screen."
        default:
          self.status = "Woof couldn’t generate speech on this device. Read the reply on screen."
        }
      }
    }
  }

  private enum PlaybackError: Error { case unsupported, audio }

  private nonisolated static func render(
    _ text: String, voice: ReplyVoice, enqueue: @MainActor (Data) async throws -> Void
  ) async throws {
    let chunks = WoofText.chunks(text)
    guard !chunks.isEmpty else { throw PlaybackError.unsupported }
    for chunk in chunks {
      try Task.checkCancellation()
      let data = try await WoofRuntime.render(chunk, voice: voice.rawValue.lowercased())
      try Task.checkCancellation()
      try await enqueue(data)
    }
  }

  private func play(_ player: AVAudioPlayer, rate: Float) throws {
    player.delegate = self
    player.enableRate = true
    player.rate = min(2, max(0.5, rate / 0.49))
    guard player.play() else { throw PlaybackError.audio }
    activeClip = player
  }

  private func waitForClip(_ token: UUID) async throws {
    // A cancelled renderer must never replace the current reply's waiter.
    guard generation == token else { throw CancellationError() }
    if activeClip != nil {
      await withCheckedContinuation { waitingForClip = $0 }
    }
    try Task.checkCancellation()
  }

  private func releaseClip() {
    activeClip = nil
    waitingForClip?.resume()
    waitingForClip = nil
  }

  nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
    Task { @MainActor in
      guard self.activeClip === player else { return }
      if flag {
        self.releaseClip()
      } else {
        self.stop()
        self.status = "Woof audio couldn’t play. Read the reply on screen."
      }
    }
  }

  nonisolated func audioPlayerDecodeErrorDidOccur(_ player: AVAudioPlayer, error: Error?) {
    audioPlayerDidFinishPlaying(player, successfully: false)
  }
}
