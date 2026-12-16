// One disposable Mac app. No UI automation, providers or user data here.
// The driver can change the visible label, select text, or swap windows.
// Only a native control action increments the counters.
import AppKit

let app = NSApplication.shared
// End immediately on physical typing. Test text is inserted only via AX.
NSEvent.addLocalMonitorForEvents(matching: .keyDown) { _ in
    NSApp.terminate(nil)
    return nil
}
app.setActivationPolicy(.regular)

final class TrialWindow: NSObject {
    let window: NSWindow
    let label = NSTextField(labelWithString: "Copper Comet")
    let edit = NSTextView(frame: NSRect(x: 22, y: 20, width: 335, height: 86))
    let first = NSButton(checkboxWithTitle: "Cobalt Check", target: nil, action: nil)
    let next = NSButton(checkboxWithTitle: "Orchid Gate", target: nil, action: nil)
    let last = NSButton(checkboxWithTitle: "Jade Sentinel", target: nil, action: nil)
    var hits = [0, 0, 0]

    init(offset: CGFloat) {
        let screen = NSScreen.main!.visibleFrame
        window = NSWindow(contentRect: NSRect(x: screen.minX + 46 + offset, y: screen.midY - 140,
                                               width: 380, height: 290),
                          styleMask: [.titled], backing: .buffered, defer: false)
        super.init()
        window.isReleasedWhenClosed = false
        window.level = .normal
        window.title = "Lab"
        label.font = .systemFont(ofSize: 21)
        label.frame = NSRect(x: 24, y: 232, width: 335, height: 38)
        window.contentView!.addSubview(label)
        for (index, button) in [first, next, last].enumerated() {
            button.frame = NSRect(x: 24, y: 198 - index * 36, width: 275, height: 29)
            button.tag = index
            button.target = self
            button.action = #selector(clicked(_:))
            window.contentView!.addSubview(button)
        }
        next.isEnabled = false
        edit.string = "Hello 🌎 Demo"
        edit.isRichText = false
        window.contentView!.addSubview(edit)
    }

    @objc func clicked(_ button: NSButton) { hits[button.tag] += 1 }
    func show() {
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(edit)
        edit.setSelectedRange(NSRange(location: 9, length: 4))
    }
    var snapshot: [String: Any] {
        let range = edit.selectedRange()
        return ["key": window.isKeyWindow, "title": window.title, "label": label.stringValue,
                "gateEnabled": next.isEnabled, "hits": hits, "checks": [first,next,last].map { $0.state == .on },
                "text": edit.string, "range": [range.location,range.length]]
    }
}

let a = TrialWindow(offset: 0)
let b = TrialWindow(offset: 26)
func report() {
    let data = try! JSONSerialization.data(withJSONObject: [a.snapshot, b.snapshot])
    print(String(decoding: data, as: UTF8.self))
    fflush(stdout)
}
DispatchQueue.main.async {
    a.show()
    app.activate(ignoringOtherApps: true)
    DispatchQueue.global().async {
        while let command = readLine() {
            DispatchQueue.main.async {
                switch command {
                case "change":
                    a.label.stringValue = "Plum Rainbow"
                case "rename": a.label.stringValue = "Mint Lantern"
                case "second": a.window.orderOut(nil); b.show()
                case "first": b.window.orderOut(nil); a.show()
                case "caret": a.edit.setSelectedRange(NSRange(location: 0, length: 0))
                case "enable": a.next.isEnabled = true
                case "move": a.window.setFrameOrigin(NSPoint(x:a.window.frame.minX+80, y:a.window.frame.minY))
                case "external":
                    if let other=NSScreen.screens.first(where:{ $0 != a.window.screen }){
                        a.window.setFrameOrigin(NSPoint(x:other.visibleFrame.minX+42,y:other.visibleFrame.midY-145))
                    }
                case "flip": a.first.state = a.first.state == .on ? .off : .on
                case "state": break
                default: return
                }
                report()
            }
        }
        DispatchQueue.main.async { NSApp.terminate(nil) }
    }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 100) { NSApp.terminate(nil) }
app.run()
