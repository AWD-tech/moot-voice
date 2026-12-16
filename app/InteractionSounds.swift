import AVFoundation

/// Short local cues. Tap's three resonances are adapted from Cuelume 0.2.8
/// (MIT, see licenses/Cuelume.txt). No file I/O or change to system volume.
final class InteractionSounds {
    enum Cue: CaseIterable {
        case tap, listening, muted, stop, send, confirm
        var tones: [(Double, Double, Double)] {
            // frequency, onset in seconds, duration
            switch self {
            case .tap: return [(1174.66,0,0.075), (1180,0,0.065), (3242,0,0.026)]
            case .listening: return [(523.25,0,0.122), (1046.5,0.088,0.147)]
            case .muted: return [(698.46,0,0.103), (349.23,0.082,0.143)]
            case .stop: return [(293.66,0,0.082), (146.83,0,0.095)]
            case .send: return []
            case .confirm: return [(659.25,0,0.182), (987.77,0.006,0.148), (1318.51,0.014,0.137)]
            }
        }
    }

    static let shared = InteractionSounds()
    var onClip: ((Data) -> Void)?
    private var clips = [Cue:Data]()
    private var players = [Cue:AVAudioPlayer]()
    private var last: AVAudioPlayer?
    var enabled: Bool {
        get { UserDefaults.standard.object(forKey:"interactionSounds") as? Bool ?? true }
        set {
            UserDefaults.standard.set(newValue,forKey:"interactionSounds")
            if !newValue { last?.stop() }
        }
    }

    static func clip(_ cue: Cue) -> Data {
        let rate = 24000
        let tones = cue.tones
        let count = Int(ceil((tones.map { $0.1 + $0.2 }.max() ?? 0.175) * Double(rate)))
        var wave = Data()
        func tag(_ text: String) { wave.append(contentsOf: text.utf8) }
        func write<T: FixedWidthInteger>(_ n: T) {
            withUnsafeBytes(of: n.littleEndian) { wave.append(contentsOf: $0) }
        }
        tag("RIFF"); write(UInt32(36 + count*2)); tag("WAVEfmt "); write(UInt32(16))
        write(UInt16(1)); write(UInt16(1)); write(UInt32(rate)); write(UInt32(rate*2))
        write(UInt16(2)); write(UInt16(16)); tag("data"); write(UInt32(count*2))
        var seed: UInt32 = 801
        var low = 0.0, band = 0.0
        for i in 0..<count {
            var sample = 0.0
            for (index, (hz, onset, length)) in tones.enumerated() {
                let t = Double(i)/Double(rate) - onset
                guard t >= 0 && t < length else { continue }
                let env = min(1,t/0.002) * exp(-5*t/length) * min(1,(length-t)/0.006)
                let gain = cue == .tap ? [0.049,0.029,0.015][index] : 0.11
                sample += gain * env * sin(2 * Double.pi * hz * t)
            }
            if cue == .send {
                // An airy sweep without a pitched bell. Seeded for repeatable tests.
                let phase = Double(i) / Double(count)
                seed = 1664525 &* seed &+ 1013904223
                let noise = Double(seed) / Double(UInt32.max) * 2 - 1
                let f = 2 * sin(Double.pi * (490 + 2700 * phase * phase) / Double(rate))
                low += f * band
                band += f * (noise - low - 0.53 * band)
                sample = 0.29 * band * pow(sin(Double.pi * phase), 1.9)
            }
            write(Int16(max(-1, min(1, sample)) * 32767))
        }
        return wave
    }

    func prepare() {
        guard enabled else { return }
        for cue in Cue.allCases where players[cue] == nil {
            let bytes = Self.clip(cue)
            clips[cue] = bytes
            players[cue] = try? AVAudioPlayer(data:bytes)
            players[cue]?.prepareToPlay()
        }
    }

    func play(_ cue: Cue) {
        guard enabled else { return }
        if players[cue] == nil { prepare() }
        last?.stop()
        last = players[cue]
        last?.currentTime = 0
        if last != nil, let bytes = clips[cue] { onClip?(bytes) }
        last?.play()
    }
}
