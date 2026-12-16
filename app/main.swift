import AppKit
import AVFoundation
import Carbon.HIToolbox

final class VoicePanel:NSPanel {
    override var canBecomeKey:Bool {true}
    var toggleInput: (() -> Void)?
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if isKeyWindow && event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command
            && event.charactersIgnoringModifiers == "d" {
            if !event.isARepeat { toggleInput?() }
            return true
        }
        return super.performKeyEquivalent(with:event)
    }
}
final class Glyph:NSButton {
    var cue: InteractionSounds.Cue? = .tap
    override func sendAction(_ action: Selector?, to target: Any?) -> Bool {
        if let cue, isEnabled { InteractionSounds.shared.play(cue) }
        return super.sendAction(action, to: target)
    }
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool { true }
    var glyph="" {didSet{needsDisplay=true}}
    var fill=MootPalette.pill {didSet{needsDisplay=true}}
    var tint=MootPalette.ink
    var size:CGFloat=14
    override func draw(_ rect:NSRect) {
        let path=NSBezierPath(roundedRect:bounds,xRadius:bounds.height/2,yRadius:bounds.height/2)
        (isHighlighted ? NSColor.labelColor.withAlphaComponent(0.22) : fill).setFill();path.fill()
        if !glyph.isEmpty {
            let config=NSImage.SymbolConfiguration(pointSize:size,weight:.semibold)
            if let symbol=NSImage(systemSymbolName:glyph,accessibilityDescription:nil)?.withSymbolConfiguration(config){
                let im=NSImage(size:symbol.size)
                im.lockFocus()
                symbol.draw(at:.zero,from:.zero,operation:.sourceOver,fraction:1)
                tint.setFill();NSRect(origin:.zero,size:im.size).fill(using:.sourceAtop);im.unlockFocus()
                im.draw(in:NSRect(x:bounds.midX-im.size.width/2,y:bounds.midY-im.size.height/2,width:im.size.width,height:im.size.height),from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
            }
        } else {
            let p=NSMutableParagraphStyle();p.alignment = .center;p.lineBreakMode = .byTruncatingTail
            let t=NSAttributedString(string:title,attributes:[.font:NSFont.systemFont(ofSize:12,weight:.medium),.foregroundColor:tint,.paragraphStyle:p])
            t.draw(in:NSRect(x:6,y:round((bounds.height-t.size().height)/2),width:bounds.width-12,height:t.size().height))
        }
    }
}
final class PillPicker:NSPopUpButton {
    override func sendAction(_ action: Selector?, to target: Any?) -> Bool {
        InteractionSounds.shared.play(.tap)
        return super.sendAction(action, to: target)
    }
    override func draw(_ dirtyRect:NSRect) {
        let radius=bounds.height/2
        let path=NSBezierPath(roundedRect:bounds,xRadius:radius,yRadius:radius)
        (isHighlighted ? NSColor.labelColor.withAlphaComponent(0.22) : MootPalette.pill).setFill()
        path.fill()
        let text=NSAttributedString(string:titleOfSelectedItem ?? "",attributes:[
            .font:NSFont.systemFont(ofSize:13,weight:.medium),.foregroundColor:MootPalette.ink])
        text.draw(at:NSPoint(x:14,y:round((bounds.height-text.size().height)/2)))
        let x=bounds.maxX-17,y=bounds.midY
        let arrows=NSBezierPath()
        arrows.lineWidth=1.6;arrows.lineCapStyle = .round;arrows.lineJoinStyle = .round
        for sign:CGFloat in [-1,1] {
            arrows.move(to:NSPoint(x:x-3.1,y:y+sign*1.8))
            arrows.line(to:NSPoint(x:x,y:y+sign*4.8))
            arrows.line(to:NSPoint(x:x+3.1,y:y+sign*1.8))
        }
        MootPalette.ink.setStroke();arrows.stroke()
    }
}
final class Voice:NSObject,NSApplicationDelegate,NSWindowDelegate,NSTextFieldDelegate{
    private var typingReviewID: String?
    func controlTextDidChange(_ note: Notification) {
        guard let field = note.object as? NSTextField, field === prompt else { return }
        if prompt.stringValue.isEmpty { typingReviewID = nil }
        else if typingReviewID == nil { typingReviewID = reviewID }
    }
    let accessSetup = PermissionSetup()
    var creditPanel: NSPanel?
    let woofVoices = ["Juno","Juno Low","Juno Bright","Mira","Mira Low","Mira Bright"]
    var woofBundle: URL? {
        guard let url = Bundle.main.url(forResource:"Woof",withExtension:nil),
              FileManager.default.fileExists(atPath:url.appendingPathComponent("woof_int8.npz").path)
              else { return nil }
        return url
    }
    let worker=Process(),input=Pipe(),output=Pipe(),audio=VoiceAudio()
    let overlay=MootOverlay(),watchIndicator=Glyph()
    var watching=false
    private let camera=MotionCamera()
    private var cameraID:String?
    private var triggerState=""
    private var suggestions:[String]=[]
    private func stopCamera(){
        cameraID=nil
        camera.stop()
        triggerState=""
    }
    private func sensors(_ event:[String:Any]){
        if event["cameraOff"] as? Bool == true { stopCamera() }
        if let id=event["cameraStop"] as? String, id==cameraID { stopCamera() }
        if let state=event["triggerState"] as? String { triggerState=state }
        if let trigger=event["cameraStart"] as? String, let id=event["triggerID"] as? String {
            cameraID=id
            triggerState="Camera"
            camera.start(trigger:trigger) { [weak self] value in
                guard let self, self.cameraID == id else { return }
                if value.hasPrefix("error:") { self.stopCamera() }
                self.send(["op":"motion","event":value,"triggerID":id])
            }
        }
        if let mode=event["inputMode"] as? String {
            if mode=="typing" { typeInstead() }
            else if mode=="mute" { endMic(); typing=true }
        }
    }
    let queue=DispatchQueue(label:"voice.pipe")
    let panel=VoicePanel(contentRect:NSRect(x:0,y:0,width:356,height:108),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    let surface=NSView(frame:NSRect(x:0,y:0,width:356,height:108))
    let prompt=NSTextField(),provider=PillPicker(),voice=PillPicker()
    let state=NSTextField(labelWithString:"Starting")
    let mic=Glyph(),runAction=Glyph(),stopButton=Glyph(),buttons=[Glyph(),Glyph(),Glyph()]
    var listening=false,token=0,keys:[EventHotKeyRef?]=[]
    let settings=UserDefaults.standard
    var labels=["Minimize","Scroll down","Clear"]
    var actions=["Minimize window","Scroll down","/clear"]
    let keyNames=["None","⌃⌥ Space","⌃⌥ .","⌃⌥ D","⌃⌥ M","⌃⌥ S","⌃⌥ 1","⌃⌥ 2","⌃⌥ 3","⌃⌥ K","⌃⌥ L"]
    let keyCodes=[0,49,47,2,46,1,18,19,20,40,37]
    var bindings=[1,2,0,0,0]
    var auto=true
    let accent=MootPalette.ink
    func add(_ view:NSView,_ x:CGFloat,_ y:CGFloat,_ w:CGFloat,_ h:CGFloat){
        view.frame=NSRect(x:x,y:y,width:w,height:h);surface.addSubview(view)
    }
    func button(_ b:Glyph,_ title:String,_ action:Selector,_ x:CGFloat,_ y:CGFloat,_ w:CGFloat,_ h:CGFloat,_ icon:String=""){
        b.title=title;b.target=self;b.action=action;b.isBordered=false;b.glyph=icon;b.toolTip=title;b.setAccessibilityLabel(title)
        add(b,x,y,w,h)
    }
    func applicationDidFinishLaunching(_ note:Notification){
        settings.register(defaults:["labels":labels,"actions":actions,"bindings":bindings,"auto":true])
        labels=settings.stringArray(forKey:"labels") ?? labels;actions=settings.stringArray(forKey:"actions") ?? actions
        bindings=settings.array(forKey:"bindings") as? [Int] ?? bindings;auto=settings.bool(forKey:"auto")
        panel.title="Moot";panel.isOpaque=false;panel.backgroundColor = .clear;panel.hasShadow=true
        panel.isMovableByWindowBackground=true;panel.isFloatingPanel=true;panel.level = .floating;panel.hidesOnDeactivate=false
        panel.isReleasedWhenClosed=false;panel.delegate=self;panel.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary]
        panel.becomesKeyOnlyIfNeeded=true
        panel.contentView=MootPalette.glass(surface,radius:23)
        overlay.onDismiss = { [weak self] id in self?.send(["op":"dismiss","anchor":id]) }
        NSEvent.addLocalMonitorForEvents(matching:[.leftMouseDown,.rightMouseDown,.keyDown]) { [weak self] event in
            guard let self, self.pop.isVisible else {return event}
            if event.type == .keyDown {
                if event.keyCode == 53 {self.hidePopover();return nil}
            } else if event.window === self.panel && ![self.settingsButton,self.actionsButton,self.expand].contains(where:{ !$0.isHidden && $0.frame.contains(self.surface.convert(event.locationInWindow,from:nil)) }) {
                self.hidePopover()
            }
            return event
        }
        NSEvent.addGlobalMonitorForEvents(matching:[.leftMouseDown,.rightMouseDown]) { [weak self] _ in self?.hidePopover() }
        button(mic,"Listen",#selector(toggle),12,59,38,38,"mic.fill")
        InteractionSounds.shared.onClip = { [weak self] bytes in
            guard let self, self.listening else { return }
            self.send(["op":"cue","wave":bytes.base64EncodedString()])
        }
        InteractionSounds.shared.prepare()
        mic.cue=nil
        stopButton.cue=nil
        sendButton.cue=nil
        runAction.cue = .confirm
        mic.fill=accent;mic.tint=MootPalette.onAccent;mic.size=17
        state.font = .systemFont(ofSize:14,weight:.semibold);state.lineBreakMode = .byTruncatingTail;add(state,60,68,136,20)
        button(watchIndicator,"Stop watching",#selector(watchScreen),171,63.5,29,29,"eye.fill")
        watchIndicator.size=13
        watchIndicator.toolTip="Watching the front window locally. Click to stop."
        button(stopButton,"Stop",#selector(stop),204,63.5,29,29,"stop.fill");stopButton.size=10
        button(actionsButton,"Quick actions",#selector(quickActions),241,63.5,29,29,"bolt");actionsButton.size=13
        button(settingsButton,"Settings",#selector(preferences),278,63.5,29,29,"slider.horizontal.3");settingsButton.size=13
        button(Glyph(),"Close",#selector(closeApp),315,63.5,29,29,"xmark")
        provider.addItems(withTitles:["Local","OpenRouter","Codex","Antigravity","Grok"])
        voice.addItems(withTitles:["System","eSpeak NG"])
        let home = FileManager.default.homeDirectoryForCurrentUser
        let woof = ["Library/Application Support/MootVoice/woof/underdog_woof/__init__.py", ".local/bin/woof-tts"]
        if woofBundle != nil || woof.contains(where: { FileManager.default.fileExists(atPath: home.appendingPathComponent($0).path) }) {
            voice.addItems(withTitles:woofVoices)
        }
        voice.addItem(withTitle:"Off")
        for (control,key) in [(provider,"provider"),(voice,"voice")] {
            if let saved = settings.string(forKey: key), control.itemTitles.contains(saved) {
                control.selectItem(withTitle: saved)
            } else { control.selectItem(at: 0) }
            control.action = #selector(options);control.target=self;control.controlSize = .regular;control.isBordered=false
        }
        field.boxType = .custom;field.fillColor=MootPalette.pill;field.borderWidth=0;field.cornerRadius=19
        add(field,12,11,332,38)
        prompt.placeholderString="Ask Moot…";prompt.target=self;prompt.action = #selector(sendText);prompt.delegate=self
        prompt.isBordered=false;prompt.drawsBackground=false;prompt.font = .systemFont(ofSize:14);prompt.focusRingType = .none
        prompt.setAccessibilityLabel("Ask Moot");add(prompt,24,20,271,20)
        button(sendButton,"Send",#selector(sendText),310,15,30,30,"arrow.up")
        sendButton.fill=accent;sendButton.tint=MootPalette.onAccent;sendButton.size=16
        caption.font = .systemFont(ofSize:14)
        caption.maximumNumberOfLines=2;caption.isSelectable=false
        caption.cell?.wraps=true;caption.cell?.truncatesLastVisibleLine=true
        add(caption,16,11,249,38)
        button(keyboard,"Type instead",#selector(typeInstead),315,15.5,29,29,"keyboard");keyboard.size=13
        button(expand,"Full reply",#selector(showDetails),278,15.5,29,29,"chevron.down");expand.size=11
        button(runAction,"Confirm",#selector(confirm),263,15.5,81,29)
        runAction.fill=accent;runAction.tint=MootPalette.onAccent
        for i in 0..<3 {
            let b=buttons[i]
            b.tag=i;b.isBordered=false;b.target=self;b.action = #selector(shortcut(_:))
        }
        drawRow()
        var type=EventTypeSpec(eventClass:OSType(kEventClassKeyboard),eventKind:UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(),{ _,event,_ in
            var id=EventHotKeyID()
            guard GetEventParameter(event,EventParamName(kEventParamDirectObject),EventParamType(typeEventHotKeyID),nil,MemoryLayout<EventHotKeyID>.size,nil,&id)==noErr else{return OSStatus(eventNotHandledErr)}
            let n=Int(id.id)
            DispatchQueue.main.async { (NSApp.delegate as? Voice)?.hot(n) };return noErr
        },1,&type,nil,nil)
        refresh()
        if !panel.setFrameUsingName("VoiceCompact108") {
            let r=NSScreen.main!.visibleFrame;panel.setFrameOrigin(NSPoint(x:r.maxX-380,y:r.maxY-128))
        }
        panel.setFrameAutosaveName("VoiceCompact108");panel.orderFrontRegardless()
        startWorker()
        accessSetup.onReopen = { [weak self] in self?.relaunch() }
        accessSetup.firstRun()
    }
    func refresh(){
        for k in keys {if let h=k {UnregisterEventHotKey(h)}};keys=[]
        for i in 0..<3 {
            let b=buttons[i];b.title=labels[i];b.setAccessibilityLabel(labels[i]);b.toolTip=actions[i];b.needsDisplay=true
        }
        for (i,n) in bindings.enumerated() where n>0 {
            var h:EventHotKeyRef?
            let rc=RegisterEventHotKey(UInt32(keyCodes[n]),UInt32(controlKey|optionKey),EventHotKeyID(signature:0x4D4F4F54,id:UInt32(i+1)),GetApplicationEventTarget(),0,&h)
            if rc != noErr {show("Shortcut in use. Choose another in Customize.")}else{keys.append(h)}
        }
        panel.toggleInput={ [weak self] in
            guard let self else {return}
            if self.listening { self.typeInstead() } else { self.toggle() }
        }
        mic.toolTip="Microphone   "+keyNames[bindings[0]];stopButton.toolTip="Stop   "+keyNames[bindings[1]]
    }
    func hot(_ n:Int){if n==1 {toggle()} else if n==2 {stop()} else if (3...5).contains(n){shortcut(buttons[n-3])}}
    @objc func closeApp(){
        hidePopover();panel.orderOut(nil)
        endMic(silent:true);stopTask()
        DispatchQueue.main.asyncAfter(deadline:.now()+0.08) { NSApp.terminate(nil) }
    }
    @objc func shortcut(_ sender:NSButton){
        hidePopover();panel.resignKey()
        let t=actions[sender.tag]
        switch t.lowercased(){case "/clear":clear();case "/check":check();case "/mic":toggle();case "/stop":stop();default:send(["op":"send","text":t])}
    }
    @objc func customize(){
        hidePopover();endMic()
        let box=NSAlert();box.messageText="Customize Moot";box.informativeText="Choose shortcuts and edit each button’s name and command. You can also use /clear, /mic, /check or /stop."
        let view=NSView(frame:NSRect(x:0,y:0,width:450,height:244))
        var fields:[NSTextField]=[],cmds:[NSTextField]=[],pickers:[NSPopUpButton]=[]
        for i in 0..<5 {
            let y=CGFloat(207-35*i)
            if i<2 {
                let l=NSTextField(labelWithString:i==0 ? "Toggle microphone" : "Stop current task");l.frame=NSRect(x:0,y:y+3,width:300,height:20);view.addSubview(l)
            }else{
                let f=NSTextField(string:labels[i-2]),c=NSTextField(string:actions[i-2])
                f.frame=NSRect(x:0,y:y,width:102,height:25);c.frame=NSRect(x:108,y:y,width:219,height:25)
                view.addSubview(f);view.addSubview(c);fields.append(f);cmds.append(c)
            }
            let k=NSPopUpButton(frame:NSRect(x:334,y:y,width:116,height:26));k.addItems(withTitles:keyNames);k.selectItem(at:bindings[i]);view.addSubview(k);pickers.append(k)
        }
        let direct=NSButton(checkboxWithTitle:"Run simple commands immediately",target:nil,action:nil)
        direct.state=auto ? .on : .off;direct.frame=NSRect(x:0,y:30,width:390,height:24);view.addSubview(direct)
        let warning=NSTextField(labelWithString:"");warning.textColor = .systemRed;warning.frame=NSRect(x:0,y:2,width:449,height:24);view.addSubview(warning)
        box.accessoryView=view;box.addButton(withTitle:"Save");box.addButton(withTitle:"Cancel");box.addButton(withTitle:"Test controls")
        box.window.level = .floating;NSApp.activate(ignoringOtherApps:true)
        while true {
            let response=box.runModal()
            if response == .alertThirdButtonReturn {check();return}
            if response != .alertFirstButtonReturn {return}
            let next=pickers.map{$0.indexOfSelectedItem},used=next.filter{$0>0}
            if Set(used).count != used.count {warning.stringValue="Use each shortcut once.";continue}
            let names=fields.map{$0.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)},tasks=cmds.map{$0.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)}
            if names.contains(where:{$0.isEmpty || $0.count>15}) || tasks.contains(where:{$0.isEmpty || $0.count>500}) {warning.stringValue="Use 1–15 characters per label and 1–500 per command.";continue}
            labels=names;actions=tasks;bindings=next;auto=direct.state == .on
            settings.set(labels,forKey:"labels");settings.set(actions,forKey:"actions");settings.set(bindings,forKey:"bindings");settings.set(auto,forKey:"auto")
            refresh();options();return
        }
    }
    let settingsButton=Glyph(),actionsButton=Glyph(),keyboard=Glyph(),expand=Glyph(),sendButton=Glyph()
    let field=NSBox(),caption=NSTextField(wrappingLabelWithString:"")
    let pop=VoicePanel(contentRect:.zero,styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    var menuKind="",pending="",reviewID="",lastHeard="",response="",typing=true
    var rawState="Starting"
    func hidePopover(){if pop.isVisible {panel.removeChildWindow(pop);pop.orderOut(nil)};menuKind=""}
    func present(_ kind:String,from button:Glyph,content:NSView){
        let dismiss=pop.isVisible && menuKind==kind
        hidePopover()
        if dismiss {return}
        let bounds=panel.screen?.visibleFrame ?? NSScreen.main!.visibleFrame
        var rect=content.bounds
        rect.origin.x=max(bounds.minX+4,min(panel.frame.minX+button.frame.midX-rect.width/2,bounds.maxX-rect.width-4))
        rect.origin.y=panel.frame.minY-rect.height-6
        if rect.minY<bounds.minY {rect.origin.y=panel.frame.maxY+6}
        pop.isOpaque=false;pop.backgroundColor = .clear;pop.hasShadow=true
        pop.isReleasedWhenClosed=false;pop.hidesOnDeactivate=false
        pop.setFrame(rect,display:false)
        pop.contentView=MootPalette.glass(content,radius:22)
        menuKind=kind
        panel.addChildWindow(pop,ordered:.above)
        pop.orderFrontRegardless()
    }
    func menuButton(_ title:String,_ selector:Selector)->Glyph{
        let b=Glyph();b.title=title;b.setAccessibilityLabel(title);b.isBordered=false;b.action=selector;b.target=self
        return b
    }
    @objc func permissions() {
        hidePopover()
        accessSetup.show()
    }
    func relaunch() {
        let confirm = NSAlert()
        confirm.messageText = "Reopen Moot?"
        confirm.informativeText = "This ends the current session and refreshes macOS permissions."
        confirm.addButton(withTitle: "Reopen")
        confirm.addButton(withTitle: "Cancel")
        guard confirm.runModal() == .alertFirstButtonReturn else { return }
        let task = Process()
        task.executableURL = URL(fileURLWithPath: "/bin/sh")
        task.arguments = ["-c", "sleep 1 && exec /usr/bin/open \"$1\"", "reopen", Bundle.main.bundlePath]
        do { try task.run(); NSApp.terminate(nil) }
        catch { show("Quit Moot and open it again to refresh permissions.") }
    }
    func voiceCredit() -> NSButton {
        let link = NSButton(title:"Voice by Underdog Woof ↗", target:self, action:#selector(openWoof))
        link.font = .systemFont(ofSize: 12)
        link.isBordered = false
        link.setAccessibilityLabel("Voice by Underdog Woof. Visit underdog.ai")
        return link
    }
    @objc func openWoof() { NSWorkspace.shared.open(URL(string:"https://underdog.ai")!) }
    func updateCredit(_ playing: Bool) {
        let usesWoof = woofVoices.contains(voice.titleOfSelectedItem ?? "")
        if playing && usesWoof {
            guard creditPanel == nil else { return }
            let frame = NSRect(x:panel.frame.midX-100, y:panel.frame.minY-33, width:200, height:28)
            let strip = NSPanel(contentRect:frame,styleMask:[.nonactivatingPanel,.borderless],backing:.buffered,defer:false)
            strip.isOpaque = false
            strip.backgroundColor = .clear
            strip.hidesOnDeactivate = false
            let content = NSView(frame:NSRect(origin:.zero,size:frame.size))
            let link = voiceCredit()
            link.frame = content.bounds
            content.addSubview(link)
            strip.contentView = MootPalette.glass(content, radius:14)
            if let bounds = panel.screen?.visibleFrame, frame.minY < bounds.minY {
                strip.setFrameOrigin(NSPoint(x:frame.minX,y:panel.frame.maxY+5))
            }
            panel.addChildWindow(strip, ordered:.above)
            strip.orderFrontRegardless()
            creditPanel = strip
        } else if let strip = creditPanel {
            panel.removeChildWindow(strip)
            strip.orderOut(nil)
            creditPanel = nil
        }
    }
    @objc func preferences(){
        let extra:CGFloat = voice.itemTitles.contains("Juno") ? 27 : 0
        let v=NSView(frame:NSRect(x:0,y:0,width:248,height:248+extra))
        for (title,control,y) in [("Provider",provider,130),("Voice",voice,90)]{
            let label=NSTextField(labelWithString:title);label.font = .systemFont(ofSize:13,weight:.medium)
            label.frame=NSRect(x:16,y:CGFloat(y)+80+extra,width:77,height:18);v.addSubview(label)
            control.removeFromSuperview();control.frame=NSRect(x:94,y:CGFloat(y)+74+extra,width:142,height:30)
            control.setAccessibilityLabel(title);v.addSubview(control)
        }
        if extra > 0 {
            let link = voiceCredit()
            link.frame = NSRect(x:10,y:162,width:192,height:24)
            let sample=menuButton("Preview voice",#selector(previewVoice))
            sample.frame=NSRect(x:205,y:161,width:28,height:28)
            sample.glyph="speaker.wave.2.fill";sample.size=12
            sample.toolTip="Preview selected voice"
            v.addSubview(sample)
            v.addSubview(link)
        }
        let sounds=menuButton("",#selector(toggleSounds(_:)))
        sounds.cue=nil
        updateSoundLabel(sounds)
        sounds.frame=NSRect(x:12,y:121,width:224,height:30);v.addSubview(sounds)
        let access=menuButton("Permissions…",#selector(permissions))
        access.frame=NSRect(x:12,y:84,width:224,height:30);v.addSubview(access)
        let edit=menuButton("Customize shortcuts",#selector(customize))
        edit.frame=NSRect(x:12,y:47,width:224,height:30);v.addSubview(edit)
        let test=menuButton("Test controls",#selector(check))
        test.frame=NSRect(x:12,y:10,width:224,height:30);v.addSubview(test)
        present("settings",from:settingsButton,content:v)
    }
    func updateSoundLabel(_ button:Glyph){
        button.title=InteractionSounds.shared.enabled ? "Button sounds · On" : "Button sounds · Off"
        button.setAccessibilityLabel(button.title)
        button.needsDisplay=true
    }
    @objc func toggleSounds(_ sender:Glyph){
        InteractionSounds.shared.enabled.toggle()
        updateSoundLabel(sender)
        InteractionSounds.shared.play(.tap)
    }
    @objc func quickActions(){
        let v=NSView(frame:NSRect(x:0,y:0,width:220,height:272))
        let watch=menuButton(watching ? "Stop watching" : "Watch my screen",#selector(watchScreen))
        watch.toolTip="Follow the front window locally until stopped. No frames are saved."
        watch.frame=NSRect(x:10,y:232,width:200,height:30);v.addSubview(watch)
        let draw=menuButton(overlay.isDrawing ? "Done" : "Draw",#selector(drawNow))
        draw.frame=NSRect(x:10,y:196,width:96,height:30);v.addSubview(draw)
        let erase=menuButton("Clear marks",#selector(eraseNow))
        erase.frame=NSRect(x:114,y:196,width:96,height:30);v.addSubview(erase)
        let pause=menuButton("Pause task",#selector(pausePlan))
        pause.frame=NSRect(x:10,y:160,width:96,height:30);v.addSubview(pause)
        let resume=menuButton("Resume task",#selector(resumePlan))
        resume.frame=NSRect(x:114,y:160,width:96,height:30);v.addSubview(resume)
        for i in 0..<3 {
            let b=buttons[i];b.removeFromSuperview()
            b.frame=NSRect(x:10,y:119-36*i,width:200,height:30);v.addSubview(b)
        }
        let edit=menuButton("Customize…",#selector(customize));edit.tint=accent
        edit.frame=NSRect(x:10,y:9,width:200,height:29);v.addSubview(edit)
        present("actions",from:actionsButton,content:v)
    }
    @objc func pausePlan(){hidePopover();panel.resignKey();send(["op":"send","text":"Pause task"])}
    @objc func resumePlan(){hidePopover();panel.resignKey();send(["op":"send","text":"Resume task"])}
    @objc func watchScreen(){
        hidePopover()
        panel.resignKey()
        send(["op":"send","text":watching ? "Stop watching" : "Watch my screen"])
    }
    @objc func drawNow(){
        hidePopover()
        overlay.handle(["kind":overlay.isDrawing ? "finish" : "draw"])
    }
    @objc func eraseNow(){
        hidePopover()
        overlay.handle(["kind":"clear"])
    }
    @objc func previewVoice(){
        guard pending.isEmpty, ["Listening","Ready"].contains(rawState) else {return}
        hidePopover();send(["op":"send","text":"Preview my voice"])
    }
    @objc func followUp(_ sender: NSButton){
        guard pending.isEmpty, suggestions.indices.contains(sender.tag),
              ["Listening","Ready"].contains(rawState) else {return}
        let command=suggestions[sender.tag]
        hidePopover();panel.resignKey()
        send(["op":"send","text":command])
    }
    @objc func showDetails(){
        let full=pending.isEmpty ? [lastHeard,response].filter{!$0.isEmpty}.joined(separator:"\n\n") : pending
        let h=min(260,max(58,(full as NSString).boundingRect(with:NSSize(width:264,height:6000),options:[.usesLineFragmentOrigin,.usesFontLeading],attributes:[.font:NSFont.systemFont(ofSize:14)]).height+12))
        let actions=pending.isEmpty && ["Ready","Listening"].contains(rawState)
            ? NextSteps.options(heard:lastHeard,answer:response,watching:watching) : []
        suggestions=actions.map{$0.command}
        let space:CGFloat=actions.isEmpty ? 0 : 38
        let v=NSView(frame:NSRect(x:0,y:0,width:306,height:h+28+space))
        for (i,a) in actions.enumerated(){
            let button=menuButton(a.title,#selector(followUp(_:)))
            button.tag=i
            button.frame=NSRect(x:12+CGFloat(i)*145,y:10,width:actions.count==1 ? 282 : 137,height:30)
            v.addSubview(button)
        }
        let scroll=NSScrollView(frame:NSRect(x:12,y:14+space,width:282,height:h))
        scroll.drawsBackground=false;scroll.hasVerticalScroller=true;scroll.autohidesScrollers=true
        let text=NSTextView(frame:NSRect(x:0,y:0,width:268,height:h))
        text.isEditable=false;text.isSelectable=true;text.drawsBackground=false;text.font = .systemFont(ofSize:14)
        text.textColor = .labelColor;text.isVerticallyResizable=true;text.isHorizontallyResizable=false
        text.textContainer?.widthTracksTextView=true;text.autoresizingMask=[.width]
        text.string=full;text.scrollToBeginningOfDocument(nil)
        scroll.documentView=text;v.addSubview(scroll);present("history",from:expand,content:v)
    }
    @objc func typeInstead(){
        hidePopover();endMic();typing=true;drawRow()
        panel.makeKeyAndOrderFront(nil);panel.makeFirstResponder(prompt)
    }
    func drawRow(){
        let review = !pending.isEmpty
        let compose=typing && !review
        for v:NSView in [field,prompt,sendButton] {v.isHidden = !compose}
        runAction.isHidden = !review
        keyboard.isHidden = compose || review
        caption.isHidden=compose
        let hasAnswer = !response.isEmpty
        let detail = hasAnswer || review || lastHeard.count>62
        expand.isHidden=compose || !detail
        expand.frame.origin.x=review ? 226 : 278
        let w:CGFloat=review ? 202 : (detail ? 256 : 292)
        let value=review ? pending : (hasAnswer ? response : (lastHeard.isEmpty ? "Speak now…" : lastHeard))
        caption.textColor=hasAnswer || review ? .labelColor : accent
        caption.preferredMaxLayoutWidth=w
        // Keep the full answer in the disclosure popover.
        var snippet=value
        if !review && hasAnswer && !value.hasPrefix("Step "), let end=value.range(of:". ")?.lowerBound {
            let first=String(value[...end])
            if (first as NSString).size(withAttributes:[.font:caption.font!]).width<=w {snippet=first}
        }
        caption.stringValue=snippet
        let needsTwo=(snippet as NSString).size(withAttributes:[.font:caption.font!]).width>w || value.contains("\n")
        let h:CGFloat=needsTwo ? 37 : 19
        caption.frame=NSRect(x:16,y:30-h/2,width:w,height:h)
        caption.toolTip=value
        let phase=["Preparing voice":"Preparing voice","Reading labels":"Reading labels","Acting":"Working","Visual search":"Working"]
        watchIndicator.isHidden = !watching
        state.frame.size.width=watching ? 107 : 136
        let label=phase[rawState] ?? rawState
        let indicator=cameraID != nil ? "Camera" : triggerState.capitalized
        state.stringValue=indicator.isEmpty ? label : (["Ready","Listening"].contains(rawState) ? indicator+" on" : indicator+" · "+label)
        state.toolTip=state.stringValue
    }
    func show(_ text:String) {
        response=text
        if !text.isEmpty {typing=false}
        drawRow()
    }
    func startWorker(){
        let dir=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/MootVoice")
        var env = ProcessInfo.processInfo.environment
        env["MOOT_WOOF_BUNDLE"] = woofBundle?.path
        worker.environment = env
        worker.executableURL=dir.appendingPathComponent("venv/bin/python")
        worker.arguments=["-Esu",dir.appendingPathComponent("engine.py").path]
        worker.standardInput=input;worker.standardOutput=output;worker.standardError=FileHandle.nullDevice
        worker.terminationHandler={ _ in DispatchQueue.main.async {self.stopCamera();self.watching=false;self.updateCredit(false);self.overlay.handle(["kind":"finish"]);self.rawState="Offline";self.show("Voice service stopped. Reopen Moot.");self.endMic()} }
        do {try worker.run()} catch {show(error.localizedDescription);return}
        options()
        DispatchQueue.global().async {
            var data=Data()
            while true {
                let chunk=self.output.fileHandleForReading.availableData
                if chunk.isEmpty {break}
                data.append(chunk)
                while let end=data.firstIndex(of:10) {
                    let item=Data(data[..<end]);data.removeSubrange(...end)
                    if let e=try? JSONSerialization.jsonObject(with:item) as? [String:Any] {
                        DispatchQueue.main.async {self.receive(e)}
                    }
                }
            }
        }
    }
    func receive(_ event:[String:Any]){
        if audio.receive(event) {return}
        sensors(event)
        if let watching=event["watching"] as? Bool {self.watching=watching}
        if let mark=event["overlay"] as? [String:Any] {overlay.handle(mark)}
        if let s=event["state"] as? String {rawState=s;updateCredit(s=="Speaking")}
        if event["heard"] != nil || event["pending"] != nil {hidePopover()}
        if let t=event["heard"] as? String {
            lastHeard=t
            if !t.isEmpty && t != "Stopped" {typing=false;response=""}
        }
        if let a=event["answer"] as? String {
            response=a
            if !a.isEmpty {typing=false}
        }
        if let p=event["pending"] as? String {
            pending=p
            reviewID=event["reviewID"] as? String ?? ""
            runAction.isEnabled = !reviewID.isEmpty
        }
        if event["heard"] as? String == "Stopped" || (event["heard"] as? String == "" && response.isEmpty) {
            lastHeard="";typing = !listening
        }
        drawRow()
        if event["reviewSteps"] as? Bool == true {showDetails()}
    }
    func send(_ event:[String:Any]){
        guard worker.isRunning, var bytes=try? JSONSerialization.data(withJSONObject:event) else{return}
        bytes.append(10)
        let packet=bytes
        queue.async { try? self.input.fileHandleForWriting.write(contentsOf:packet) }
    }
    @objc func options(){
        let p=provider.titleOfSelectedItem ?? "Local",v=voice.titleOfSelectedItem ?? "System"
        provider.needsDisplay=true;voice.needsDisplay=true
        settings.set(p,forKey:"provider");settings.set(v,forKey:"voice")
        send(["op":"options","provider":p,"voice":v.lowercased(),"auto":auto])
    }
    @objc func sendText(){
        let t=prompt.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
        if !t.isEmpty && worker.isRunning {
            let token = typingReviewID ?? ""
            typingReviewID = nil
            InteractionSounds.shared.play(.send);prompt.stringValue="";panel.resignKey()
            send(["op":"send","text":t,"reviewID":token])
        }
    }
    @objc func confirm(){
        guard !reviewID.isEmpty else { return }
        hidePopover();panel.resignKey()
        runAction.isEnabled=false
        send(["op":"approve","reviewID":reviewID])
    }
    @objc func stop(){InteractionSounds.shared.play(.stop);stopTask()}
    func stopTask(){stopCamera();hidePopover();overlay.handle(["kind":"finish"]);send(["op":"stop"])}
    @objc func clear(){send(["op":"clear"])}
    @objc func check(){
        hidePopover()
        if !CGPreflightScreenCaptureAccess() {CGRequestScreenCaptureAccess()}
        send(["op":"check"])
    }
    @objc func toggle(){
        if listening {endMic();typing=true;drawRow();return}
        guard worker.isRunning else {show("Voice service stopped. Reopen Moot.");return}
        token+=1;let id=token
        AVCaptureDevice.requestAccess(for:.audio){ ok in DispatchQueue.main.async {
            guard id==self.token else{return}
            if ok {self.beginMic()}
            else {self.show("Allow Moot in System Settings → Privacy & Security → Microphone. You can still type.")}
        }}
    }
    func beginMic(){
        guard !listening else{return}
        guard worker.isRunning else { show("Voice service stopped. Reopen Moot.");return }
        do {try audio.start { [weak self] message in self?.send(message) };listening=true;mic.title="Mic off";mic.fill=accent;mic.glyph="waveform";mic.setAccessibilityLabel("Mic off")
            typing=false;lastHeard="";response="";drawRow()
            send(["op":"mic","on":true,"duplex":audio.duplex]);panel.resignKey()
            InteractionSounds.shared.play(.listening)
        } catch {show(error.localizedDescription)}
    }
    func endMic(silent:Bool=false){
        token+=1
        guard listening else{return}
        stopCamera();audio.stop();listening=false;mic.title="Listen";mic.fill=accent;mic.glyph="mic.fill";mic.setAccessibilityLabel("Listen")
        send(["op":"mic","on":false])
        if !silent {InteractionSounds.shared.play(.muted)}
    }
    func windowWillClose(_ notification:Notification){if notification.object as? NSWindow === panel {NSApp.terminate(nil)}}
    func applicationWillTerminate(_ notification:Notification){
        endMic(silent:true);stopTask();queue.sync {try? input.fileHandleForWriting.close()}
    }
}
signal(SIGPIPE,SIG_IGN)
let app=NSApplication.shared
let delegate=Voice()
app.delegate=delegate
app.setActivationPolicy(.accessory)
app.run()
