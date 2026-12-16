import AppKit
let app = NSApplication.shared
final class Fixture:NSObject {
    let panel = NSPanel(contentRect:NSRect(x:22,y:90,width:320,height:218), styleMask:[.titled,.nonactivatingPanel],backing:.buffered,defer:false)
    let state = NSTextField(labelWithString:"Ready")
    let check = NSButton(checkboxWithTitle:"Cobalt Check",target:nil,action:nil)
    let details = NSButton(title:"Show Details",target:nil,action:nil)
    let entry = NSButton(checkboxWithTitle:"Sentinel",target:nil,action:nil)
    @objc func checked() {
        state.stringValue = check.state == .on ? "Checked" : "Unchecked"
        details.isEnabled = check.state == .on
        print(state.stringValue)
        fflush(stdout)
    }
    @objc func show() {
        state.stringValue = "Details shown"
        details.title = "Hide Details"
        print(state.stringValue)
        fflush(stdout)
    }
    func start(){
        panel.title="Moot Test Controls"
        panel.level = .floating
        panel.hidesOnDeactivate=false
        panel.isReleasedWhenClosed=false
        for (v,y) in [(state,162), (check,118), (details,74), (entry,30)] as [(NSView,Int)] {
            v.frame=NSRect(x:35,y:y,width:250,height:30)
            panel.contentView!.addSubview(v)
        }
        check.target=self
        check.action=#selector(checked)
        details.target=self
        details.action=#selector(show)
        details.isEnabled=false
        panel.becomesKeyOnlyIfNeeded=true
        panel.orderFrontRegardless()
        print("ready")
        fflush(stdout)
    }
}
let target = Fixture()
app.setActivationPolicy(.accessory)
target.start()
DispatchQueue.main.asyncAfter(deadline:.now()+35) {NSApp.terminate(nil)}
app.run()
