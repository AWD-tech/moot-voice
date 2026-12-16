import AppKit

// Use a standard document window. A titled NSPanel exposes the dialog
// subrole, which Moot must reject even for a test process.
// Order it front without requesting key status or activating this app.

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(contentRect: NSRect(x:42,y:110,width:330,height:144), styleMask:[.titled], backing:.buffered,defer:false)
window.title="Moot dictation fixture"
window.level = .floating
window.hidesOnDeactivate=false
window.isReleasedWhenClosed=false
let text = NSTextView(frame:NSRect(x:16,y:14,width:290,height:110))
text.string="Hello 🌎 Demo"
text.isRichText=false
text.isEditable=true
window.contentView!.addSubview(text)
text.setSelectedRange(NSRange(location:9,length:4))
window.orderFrontRegardless()
print("ready")
fflush(stdout)
DispatchQueue.main.asyncAfter(deadline:.now()+16) {NSApp.terminate(nil)}
app.run()
