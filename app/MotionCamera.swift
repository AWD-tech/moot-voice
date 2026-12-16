import Foundation
import AVFoundation
import Vision

// A point is a transient hand center, or (0, pitch in radians) for a nod.
// No image, face descriptor or hand shape belongs in gesture state.
struct MotionDetector {
    let mode: String
    private var lastTime = -Double.infinity
    private var blockedUntil = -Double.infinity
    private var anchor: CGPoint?
    private var since = 0.0
    private var direction = 0
    private var swings = 0
    private var stroke: [CGPoint] = []
    private var lastMove = 0.0
    private var samples: [[CGPoint]] = []

    init(_ mode: String) { self.mode = mode }

    var instruction: String {
        switch mode {
        case "wave": return "Wave one hand side to side."
        case "nod": return "Face the camera, then nod down and back up."
        default:
            if samples.count == 3 { return "Motion learned. Repeat it to wake Moot." }
            return "Example \(samples.count+1) of 3. Hold still, move one hand, then pause."
        }
    }

    private mutating func reset() {
        anchor = nil
        direction = 0
        swings = 0
        stroke.removeAll()
    }

    mutating func observe(_ point: CGPoint?, at t: Double) -> String? {
        guard t.isFinite, t > lastTime else { return nil }
        if t-lastTime > 0.38 { reset() }
        lastTime = t
        guard t >= blockedUntil, let p = point, p.x.isFinite, p.y.isFinite else {
            reset()
            return nil
        }
        guard let a = anchor else {
            anchor = p
            since = t
            return nil
        }
        switch mode {
        case "wave":
            if t-since > 2.3 || abs(p.y-a.y) > 0.22 {
                reset()
                return nil
            }
            let dx = p.x-a.x
            if abs(dx) >= 0.16 {
                let step = dx > 0 ? 1 : -1
                if direction != step {
                    swings += 1
                    direction = step
                }
                anchor = p
            } else if CGFloat(direction)*dx > 0 {
                anchor = p
            }
            guard swings >= 3, t-since >= 0.32 else { return nil }
        case "nod":
            if t-since > 1.8 || abs(p.y) > 0.85 || p.y-a.y < -0.14 {
                reset()
                return nil
            }
            if p.y-a.y >= 0.19 {
                if swings == 0 { lastMove = t }
                swings += 1
            }
            guard swings >= 2, t-lastMove >= 0.12, t-since >= 0.26,
                  abs(p.y-a.y) < 0.08 else { return nil }
        case "motion":
            if stroke.isEmpty {
                if t-since < 0.32 {
                    if distance(p,a) > 0.035 { anchor = p; since = t }
                    return nil
                }
                guard distance(p,a) > 0.05 else { return nil }
                stroke = [a,p]
                lastMove = t
                since = t
                return nil
            }
            if t-since > 2.8 || stroke.count > 64 {
                reset()
                return nil
            }
            if let end = stroke.last, distance(p,end) > 0.023 {
                stroke.append(p)
                lastMove = t
            }
            guard t-lastMove >= 0.34 else { return nil }
            let path = normalizedPath(stroke)
            reset()
            guard let path else { return nil }
            blockedUntil = t+0.8
            let consistent = samples.allSatisfy { example in
                zip(example,path).map { distance($0,$1) }.reduce(0,+)/CGFloat(path.count) < 0.125
            }
            if samples.count < 3 {
                guard consistent else { return "progress:Try that same motion again. Keep the same direction." }
                samples.append(path)
                return "progress:"+instruction
            }
            guard consistent else { return nil }
        default: return nil
        }
        reset()
        blockedUntil = t+2
        return "trigger"
    }

    private func distance(_ a: CGPoint, _ b: CGPoint) -> CGFloat {
        hypot(a.x-b.x,a.y-b.y)
    }

    // Resample by traveled distance. Store only a coarse, relative path. Speed
    // and the starting position in the frame are intentionally discarded.
    private func normalizedPath(_ points: [CGPoint]) -> [CGPoint]? {
        guard points.count >= 4, let start = points.first else { return nil }
        var cumulative: [CGFloat] = [0]
        for (a,b) in zip(points,points.dropFirst()) {
            cumulative.append(cumulative.last! + distance(a,b))
        }
        let length = cumulative.last!
        guard length > 0.19, points.contains(where:{ distance($0,start) > 0.14 }) else { return nil }
        var index = 1
        var result: [CGPoint] = []
        for i in 1...12 {
            let target = length*CGFloat(i)/12
            while index+1 < points.count && cumulative[index] < target { index += 1 }
            let fraction = (target-cumulative[index-1])/(cumulative[index]-cumulative[index-1])
            let a = points[index-1], b = points[index]
            result.append(CGPoint(x:(a.x+(b.x-a.x)*fraction-start.x)/length,
                                  y:(a.y+(b.y-a.y)*fraction-start.y)/length))
        }
        return result
    }
}

// Main-thread owner. Each explicit start creates a new identity. An old
// permission reply, frame or interruption cannot wake a new session.
final class MotionCamera {
    private var active: MotionStream?
    private var generation = UUID()
    private let queue = DispatchQueue(label:"Moot.motion.camera",qos:.userInitiated)

    func start(trigger: String, notify: @escaping (String)->Void) {
        dispatchPrecondition(condition:.onQueue(.main))
        stop()
        guard ["wave","nod","motion"].contains(trigger) else {
            notify("error:Choose wave, nod or motion.")
            return
        }
        let id = generation
        let result: (Bool)->Void = { [weak self] allowed in
            DispatchQueue.main.async {
                guard let self, self.generation == id else { return }
                guard allowed else {
                    notify("error:Allow Moot under Privacy & Security → Camera.")
                    return
                }
                let stream = MotionStream(queue:self.queue,mode:trigger) { [weak self] message in
                    DispatchQueue.main.async {
                        guard let self, self.generation == id else { return }
                        if message.hasPrefix("error:") { self.stop() }
                        notify(message)
                    }
                }
                self.active = stream
                stream.begin()
            }
        }
        switch AVCaptureDevice.authorizationStatus(for:.video) {
        case .authorized: result(true)
        case .notDetermined: AVCaptureDevice.requestAccess(for:.video,completionHandler:result)
        default: result(false)
        }
    }

    func stop() {
        dispatchPrecondition(condition:.onQueue(.main))
        generation = UUID()
        active?.close()
        active = nil
    }

    deinit { active?.close() }
}

private final class MotionStream: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    private let queue: DispatchQueue
    private let send: (String)->Void
    private let session = AVCaptureSession()
    private let output = AVCaptureVideoDataOutput()
    private var detector: MotionDetector
    private var observers: [NSObjectProtocol] = []
    private var ended = false
    private var started = false
    private var lastFrame = 0.0
    private var failures = 0
    private var timer: DispatchSourceTimer?
    private let stateLock = NSLock()
    private var cancelled = false

    private var closing: Bool {
        stateLock.lock()
        defer { stateLock.unlock() }
        return cancelled
    }

    init(queue: DispatchQueue,mode: String,send: @escaping (String)->Void) {
        self.queue = queue
        detector = MotionDetector(mode)
        self.send = send
    }

    func begin() { queue.async { [weak self] in self?.open() } }
    func close() {
        // Cancellation must be visible before a pending open reaches the
        // capture queue. Device configuration and release stay serialized.
        stateLock.lock()
        cancelled = true
        stateLock.unlock()
        queue.async { self.finish() }
    }

    private func finish(_ failure: String? = nil) {
        guard !ended else { return }
        ended = true
        timer?.cancel()
        timer = nil
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers.removeAll()
        output.setSampleBufferDelegate(nil, queue:nil)
        if session.isRunning { session.stopRunning() }
        for item in session.outputs { session.removeOutput(item) }
        for item in session.inputs { session.removeInput(item) }
        detector = MotionDetector(detector.mode)
        if let failure { send("error:"+failure) }
    }

    private func open() {
        guard !ended, !closing else { return }
        guard let camera = AVCaptureDevice.default(for:.video),
              let input = try? AVCaptureDeviceInput(device:camera),session.canAddInput(input) else {
            finish("Camera unavailable. Check the connection and camera permission.")
            return
        }
        session.addInput(input)
        if session.canSetSessionPreset(.vga640x480) { session.sessionPreset = .vga640x480 }
        output.alwaysDiscardsLateVideoFrames = true
        guard session.canAddOutput(output) else {
            finish("Could not connect to the camera.")
            return
        }
        output.setSampleBufferDelegate(self,queue:queue)
        session.addOutput(output)
        for note in [AVCaptureSession.runtimeErrorNotification, AVCaptureSession.wasInterruptedNotification,
                     AVCaptureSession.didStopRunningNotification] {
            observers.append(NotificationCenter.default.addObserver(forName:note,object:session,queue:nil) {
                [weak self] _ in self?.interrupted()
            })
        }
        guard !closing else { finish(); return }
        session.startRunning()
        guard !closing else { finish(); return }
        guard session.isRunning else { finish("The camera could not start."); return }
        lastFrame = ProcessInfo.processInfo.systemUptime
        let watch = DispatchSource.makeTimerSource(queue:queue)
        watch.schedule(deadline:.now()+5,repeating:2)
        watch.setEventHandler { [weak self] in
            guard let self else { return }
            if ProcessInfo.processInfo.systemUptime-self.lastFrame > 4 {
                self.finish("No video received. Check the camera and try again.")
            }
        }
        timer = watch
        watch.resume()
    }

    private func interrupted() {
        queue.async { [weak self] in self?.finish("Camera interrupted. Start it again when ready.") }
    }

    func captureOutput(_ output: AVCaptureOutput,didOutput sampleBuffer: CMSampleBuffer,
                       from connection: AVCaptureConnection) {
        guard !ended, !closing, session.isRunning,
              let buffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        let t = ProcessInfo.processInfo.systemUptime
        if started && t-lastFrame < 0.065 { return }
        lastFrame = t
        if !started {
            started = true
            send("started")
            send("progress:"+detector.instruction)
        }
        autoreleasepool {
            do {
                let point = try observation(in:buffer)
                failures = 0
                if let event = detector.observe(point,at:t) { send(event) }
            } catch {
                failures += 1
                _ = detector.observe(nil,at:t)
                if failures >= 5 {
                    queue.async { self.finish("Motion recognition failed. Check the camera and try again.") }
                }
            }
        }
    }

    private func observation(in buffer: CVPixelBuffer) throws -> CGPoint? {
        let handler = VNImageRequestHandler(cvPixelBuffer:buffer,orientation:.up)
        if detector.mode == "nod" {
            let request = VNDetectFaceRectanglesRequest()
            request.revision = VNDetectFaceRectanglesRequestRevision3
            try handler.perform([request])
            guard let faces = request.results, faces.count == 1, let face = faces.first,
                  face.confidence >= 0.65, abs(face.yaw?.doubleValue ?? 0) < 0.52,
                  let pitch = face.pitch else { return nil }
            return CGPoint(x:0,y:pitch.doubleValue)
        }
        let request = VNDetectHumanHandPoseRequest()
        request.maximumHandCount = 2
        try handler.perform([request])
        guard let hands = request.results, hands.count == 1, let hand = hands.first else { return nil }
        let center = try hand.recognizedPoint(.middleMCP)
        guard center.confidence >= 0.55 else { return nil }
        return center.location
    }
}
