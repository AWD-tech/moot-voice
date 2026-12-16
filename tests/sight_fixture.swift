import AppKit
let app=NSApplication.shared
final class Target:NSObject {
 let window=NSWindow(contentRect:NSRect(x:0,y:0,width:320,height:184),styleMask:[.titled,.closable],backing:.buffered,defer:false)
 let label=NSTextField(labelWithString:"Waiting for a click")
 var count=0
 @objc func hit(_ b:NSButton){
    count+=1
    let mouse=NSApp.currentEvent?.type == .leftMouseUp
    label.stringValue="Received \(count) real clicks"
    print("received \(count) mouse-up=\(mouse) at \(ProcessInfo.processInfo.systemUptime)")
    fflush(stdout)
 }
 func show(){
    let button=NSButton(title:"Cobalt Check",target:self,action:#selector(hit(_:)))
    button.bezelStyle = .rounded;button.controlSize = .large
    button.frame=NSRect(x:50,y:50,width:220,height:46)
    label.alignment = .center;label.frame=NSRect(x:10,y:112,width:300,height:20)
    window.contentView!.addSubview(button);window.contentView!.addSubview(label)
    window.title="Moot • Safe click test";window.setFrameOrigin(NSPoint(x:32,y:195));window.orderFrontRegardless()
    if CommandLine.arguments.contains("--active") {window.makeKeyAndOrderFront(nil);app.activate(ignoringOtherApps:true)}
 }
}
let target=Target()
app.setActivationPolicy(.regular)
DispatchQueue.main.asyncAfter(deadline:.now()+0.25) { target.show() }
signal(SIGUSR1,SIG_IGN)
let source=DispatchSource.makeSignalSource(signal:SIGUSR1,queue:.main)
source.setEventHandler {target.label.stringValue="Plum Rainbow"}
source.resume()
app.run()
