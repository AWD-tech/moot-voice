import AppKit

// Native event log and a movable, accessible button. No real app documents.
func logEvent(_ name: String) { print(name); fflush(stdout) }
final class Tile: NSButton {
    override func mouseDown(with event: NSEvent) { logEvent("down") }
    override func mouseDragged(with event: NSEvent) { logEvent("drag") }
    override func mouseUp(with event: NSEvent) {
        let p = superview!.convert(event.locationInWindow, from:nil)
        setFrameOrigin(NSPoint(x:p.x-frame.width/2, y:p.y-frame.height/2))
        logEvent("up")
    }
    override func otherMouseDown(with event: NSEvent) {
        if event.buttonNumber == 2 { logEvent("middle down") }
    }
    override func otherMouseUp(with event: NSEvent) {
        if event.buttonNumber == 2 {
            title="Jade Pivot"
            logEvent("middle up")
        }
    }
    override func rightMouseDown(with event: NSEvent) { logEvent("right down") }
    override func rightMouseUp(with event: NSEvent) {
        title="Copper Dial"
        logEvent("right up")
    }
}
let app = NSApplication.shared
app.setActivationPolicy(.regular)
let win = NSWindow(contentRect:NSRect(x:0,y:0,width:490,height:340),
                   styleMask:[.titled],backing:.buffered,defer:false)
win.title="Moot pointer fixture"
win.level = .floating
let destination = Tile(title:"Amber Pool",target:nil,action:nil)
let tile = Tile(title:"Violet Tile",target:nil,action:nil)
for (view,x) in [(destination,288),(tile,40)] {
    view.frame=NSRect(x:x,y:251,width:160,height:42)
    win.contentView!.addSubview(view)
}
final class ScrollSheet:NSView {
    override var isFlipped: Bool { true }
}
let area=NSScrollView(frame:NSRect(x:30,y:24,width:430,height:192))
area.scrollerStyle = .legacy
area.hasHorizontalScroller=true
area.hasVerticalScroller=true
area.autohidesScrollers=false
let sheet=ScrollSheet(frame:NSRect(x:0,y:0,width:1460,height:1630))
for index in 0..<45 {
    let row=NSTextField(labelWithString:"Row \(index)     •     "+String(repeating:"Accessible test sheet     ",count:8))
    row.frame=NSRect(x:10,y:10+index*34,width:1430,height:28)
    sheet.addSubview(row)
}
area.documentView=sheet
win.contentView!.addSubview(area)
area.contentView.postsBoundsChangedNotifications=true
let watch=NotificationCenter.default.addObserver(forName:NSView.boundsDidChangeNotification,
    object:area.contentView,queue:.main) { _ in
    let p = area.contentView.bounds.origin
    logEvent("scroll \(p.x) \(p.y)")
}
win.center()
win.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps:true)
DispatchQueue.main.asyncAfter(deadline:.now()+25) {NSApp.terminate(nil)}
app.run()
