import Foundation

// No camera, permission dialogs, image fixtures or microphone.
@main
struct MotionCameraTests {
    static func main() {
        var wave = MotionDetector("wave")
        var t = 0.0
        let swing = [0.2,0.3,0.45,0.34,0.2,0.32,0.48]
        func waveOnce() -> [String] {
            swing.compactMap { x in
                t += 0.08
                return wave.observe(CGPoint(x:x,y:0.5),at:t)
            }
        }
        precondition(waveOnce() == ["trigger"])
        precondition(waveOnce().isEmpty)
        t += 2
        precondition(waveOnce() == ["trigger"])
        t += 2
        for i in 0..<50 {
            t += 0.08
            precondition(wave.observe(CGPoint(x:0.5+0.02*sin(t),y:Double(i)*0.01),at:t)==nil)
        }
        for value: Double? in [0.2,0.4,nil,0.2,0.4] {
            t += 0.08
            precondition(wave.observe(value.map{ CGPoint(x:$0,y:0.5) },at:t)==nil)
        }
        var nod = MotionDetector("nod")
        func pitches(_ values: [Double?]) -> [String] {
            values.compactMap { value in
                t += 0.1
                return nod.observe(value.map { CGPoint(x:0,y:$0) },at:t)
            }
        }
        precondition(pitches([0,0.01,0.1,0.25,0.23,0.03]) == ["trigger"])
        t += 3
        precondition(pitches([0,-0.21,-0.24,0,nil,0,0.25,0,nil,0.25,nil,0]).isEmpty)
        t += 2
        precondition(pitches([0,0.1,0.23,0.28]).isEmpty)
        t += 0.6
        precondition(pitches([0]).isEmpty)

        var custom = MotionDetector("motion")
        func example(_ direction: Double, x:Double = 0.4) -> [String] {
            t += 2.1
            return [0,0,0,0,0,0.06,0.13,0.21,0.29,0.29,0.29,0.29,0.29].compactMap { offset in
                t += 0.1
                return custom.observe(CGPoint(x:x+direction*offset,y:0.4),at:t)
            }
        }
        precondition(example(0.12).isEmpty)
        precondition(example(1).first?.contains("2 of 3")==true)
        precondition(example(-1).first?.contains("same direction")==true)
        precondition(example(1,x:0.2).first?.contains("3 of 3")==true)
        precondition(example(0.9).first?.contains("learned")==true)
        precondition(example(-1).isEmpty)
        precondition(example(1,x:0.54)==["trigger"])
        custom = MotionDetector("motion")
        precondition(example(1).first?.contains("2 of 3")==true)
        print("Motion wave, nod, calibration, changed direction, idle, gap, cooldown and reset passed.")
    }
}
