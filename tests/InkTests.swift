import AppKit

@main enum InkTests {
    static func main() throws {
        _ = NSApplication.shared
        func ring(_ x:CGFloat) -> Mark {
            Mark.make(kind:"circle", at:NSPoint(x:x,y:90), size:NSSize(width:54,height:52),
                      text:"", in:NSRect(x:0,y:0,width:300,height:180))
        }
        for (w,h,expected) in [(16.0,16.0,31.0),(90,18,106),(1200,32,152)] {
            let circle = Mark.make(kind:"circle", at:NSPoint(x:18,y:90),
                                   size:NSSize(width:w,height:h),text:"",
                                   in:NSRect(x:0,y:0,width:350,height:200))
            circle.advance(0,reduceMotion:true)
            let rect=circle.path.bounds
            precondition(abs(rect.width-rect.height)<6 && abs(rect.width-expected)<5 && rect.minX>=3)
            circle.ink="dark"
            precondition(circle.strokeColor.blueComponent>circle.strokeColor.redComponent)
            circle.ink="light"
            precondition(circle.strokeColor.redComponent>circle.strokeColor.blueComponent)
        }
        let mark = ring(75)
        mark.ink="light"
        let began = ProcessInfo.processInfo.systemUptime
        var previous = 0
        for (i,elapsed) in [0.06,0.18,0.28,0.65].enumerated() {
            let moving = mark.advance(began+elapsed,reduceMotion:false)
            precondition(moving == (i < 3))
            precondition(mark.path.elementCount > previous)
            previous = mark.path.elementCount
            let image = NSImage(size:NSSize(width:150,height:180))
            image.lockFocus()
            NSColor.windowBackgroundColor.setFill()
            NSRect(x:0,y:0,width:150,height:180).fill()
            mark.paint()
            image.unlockFocus()
            let bitmap = NSBitmapImageRep(data:image.tiffRepresentation!)!
            try bitmap.representation(using:.png,properties:[:])!.write(
                to: URL(fileURLWithPath:".build/stroke-\(i).png"))
        }
        precondition(abs(mark.path.bounds.width-mark.path.bounds.height)<5)
        // Finish the initial pen movement before checking a separate move.
        RunLoop.current.run(until: Date(timeIntervalSinceNow:0.4))
        let moved = ring(155)
        moved.follow(mark)
        let now = ProcessInfo.processInfo.systemUptime
        precondition(moved.advance(now+0.07,reduceMotion:false))
        precondition(moved.path.bounds.midX > 75 && moved.path.bounds.midX < 154)
        precondition(!moved.advance(now+1,reduceMotion:false))
        precondition(abs(moved.path.bounds.midX-mark.path.bounds.midX-80)<1)
        let reduced = ring(90)
        precondition(!reduced.advance(now,reduceMotion:true))
        precondition(reduced.path.elementCount==previous)
        print("Ink animation, tracking and Reduce Motion passed.")
    }
}
