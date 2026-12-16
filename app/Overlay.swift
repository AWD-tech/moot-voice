import AppKit

// Mark coordinates are in Quartz points (top-left origin), just like AX and OCR.
// Each canvas is flipped, so Retina displays need translation only, never scaling.
final class Mark {
    let path = NSBezierPath()
    var note: NSAttributedString?
    var diagram: InkDiagram?
    var anchor: String?
    var filled = false
    var badge: String?
    var ink: String?
    var strokeColor: NSColor {
        switch ink {
        case "dark": return NSColor(srgbRed:0.075,green:0.12,blue:0.54,alpha:1)
        case "light": return NSColor(srgbRed:1,green:0.87,blue:0.30,alpha:1)
        default: return NSColor(white:0.97,alpha:1)
        }
    }
    var bounds: NSRect { path.bounds.insetBy(dx: -5, dy: -5) }

    // Draw the loop at the nib, slowing on tight corners. Keep point samples
    // so moving a completed annotation never starts the drawing over.
    private var loop = [NSPoint]()
    var animating = false
    private var lengths = [CGFloat]()
    private var startTime: TimeInterval = 0
    private var duration: TimeInterval = 0
    private var offset = NSSize.zero
    private var movingSince: TimeInterval = 0
    private var target = NSRect.zero
    private var kind = ""
    private var translated = NSSize.zero

    private func circle(_ rect:NSRect) {
        target = rect
        startTime = ProcessInfo.processInfo.systemUptime
        let a = rect.width / 2, b = rect.height / 2
        var distance: CGFloat = 0
        for i in 0...180 {
            let t = CGFloat(i)/180
            let angle = 0.64*CGFloat.pi - 2.09*CGFloat.pi*t
            let radius = 1 + 0.016*sin(3*angle+0.42) + 0.009*sin(5*angle)
            let x = a*radius*cos(angle)
            let y = b*radius*sin(angle) - 0.022*x + 2.6*(t-0.5)
            let p = NSPoint(x:rect.midX+x, y:rect.midY+y)
            if let last = loop.last { distance += hypot(p.x-last.x,p.y-last.y) }
            loop.append(p)
            lengths.append(distance)
        }
        duration = min(0.58, max(0.36, Double(distance)/1150))
    }

    func follow(_ previous:Mark) {
        guard kind == previous.kind else { return }
        let now = ProcessInfo.processInfo.systemUptime
        startTime = previous.startTime
        duration = previous.duration
        let from = previous.shift(now)
        let dx = previous.target.midX + from.width - target.midX
        let dy = previous.target.midY + from.height - target.midY
        // Don't sweep across unrelated apps on large jumps.
        if hypot(dx,dy) < 280 {
            offset = NSSize(width:dx,height:dy)
            movingSince = now
        }
    }

    private func shift(_ now:TimeInterval) -> NSSize {
        let f = pow(max(0,1-(now-movingSince)/0.15),3)
        return NSSize(width:offset.width*f, height:offset.height*f)
    }

    @discardableResult func advance(_ now:TimeInterval, reduceMotion:Bool) -> Bool {
        guard let length = lengths.last else {
            guard movingSince > 0 else { return false }
            let delta = reduceMotion ? NSSize.zero : shift(now)
            var change = AffineTransform()
            change.translate(x:delta.width-translated.width, y:delta.height-translated.height)
            path.transform(using:change)
            translated = delta
            animating = delta != .zero
            return animating
        }
        let p = reduceMotion ? 1 : min(1, max(0, (now-startTime)/duration))
        let end = length * (p - 0.102*sin(2*Double.pi*p))
        let delta = reduceMotion ? NSSize.zero : shift(now)
        path.removeAllPoints()
        for i in loop.indices {
            var point = loop[i]
            if lengths[i] > end && i > 0 {
                let fraction = (end-lengths[i-1])/(lengths[i]-lengths[i-1])
                point.x = loop[i-1].x + (point.x-loop[i-1].x)*fraction
                point.y = loop[i-1].y + (point.y-loop[i-1].y)*fraction
            }
            point.x += delta.width
            point.y += delta.height
            if i==0 { path.move(to:point) } else { path.line(to:point) }
            if lengths[i] >= end && i > 0 { break }
        }
        animating = p < 1 || delta != .zero
        return animating
    }

    func paint() {
        if let diagram { diagram.paint(); return }
        if let badge {
            NSColor.black.setFill();path.fill()
            NSColor.white.setStroke();path.lineWidth=1.8;path.stroke()
            let label=NSAttributedString(string:badge,attributes:[
                .foregroundColor:NSColor.white,.font:NSFont.monospacedDigitSystemFont(ofSize:13,weight:.bold)])
            let center=path.bounds
            label.draw(at:NSPoint(x:center.midX-label.size().width/2,y:center.midY-label.size().height/2))
            return
        }
        path.lineJoinStyle = .round
        path.lineCapStyle = .round
        let width: CGFloat = kind == "circle" ? min(3.4,max(2.4,target.width/23)) : 3.5
        let halo: NSColor = ink == "dark" ? .white : .black
        halo.withAlphaComponent(0.89).set()
        path.lineWidth = filled ? 3 : width + (kind == "circle" ? 2.5 : 3.5)
        path.stroke()
        strokeColor.set()
        if filled { path.fill() }
        else { path.lineWidth = width; path.stroke() }
        if let note { note.draw(in: path.bounds.insetBy(dx: 13, dy: 9)) }
    }

    static func make(kind: String, at p: NSPoint, size: NSSize, text: String, in area: NSRect) -> Mark {
        let mark = Mark()
        mark.kind = kind
        mark.target = NSRect(origin:p,size:.zero)
        let path = mark.path
        // Reflect callouts toward available space near display edges.
        let dx: CGFloat = p.x > area.midX ? -1 : 1
        let dy: CGFloat = p.y > area.midY ? -1 : 1
        func q(_ x: CGFloat, _ y: CGFloat) -> NSPoint {
            NSPoint(x: p.x + dx * x, y: p.y + dy * y)
        }
        switch kind {
        case "number":
            let left=p.x-size.width/2-15, right=p.x+size.width/2+15
            let center=left>=area.minX+13 ? left : (right<=area.maxX-13 ? right : p.x)
            let y=(center==p.x ? p.y-size.height/2-14 : p.y)
            let origin=NSPoint(x:max(area.minX+2,min(center-11,area.maxX-24)),
                               y:max(area.minY+2,min(y-11,area.maxY-24)))
            path.appendOval(in:NSRect(origin:origin,size:NSSize(width:22,height:22)))
            mark.badge=text
        case "diagram", "label":
            let diagram = InkDiagram(kind:kind,text:text,at:p,in:area)
            mark.diagram=diagram
            path.append(NSBezierPath(rect:diagram.bounds))
        case "note":
            let string = NSAttributedString(string: String(text.prefix(300)), attributes: [
                .font: NSFont.systemFont(ofSize: 15, weight: .medium), .foregroundColor: NSColor.black
            ])
            let box = string.boundingRect(with: NSSize(width: min(280,area.width - 40), height: area.height - 38),
                                          options: [.usesLineFragmentOrigin,.usesFontLeading])
            let w = ceil(box.width) + 26, h = ceil(box.height) + 18
            let rect = NSRect(x: max(area.minX+6,min(area.maxX-w-6,p.x+(dx > 0 ? 14 : -w-14))),
                              y: max(area.minY+6,min(area.maxY-h-6,p.y+(dy > 0 ? 14 : -h-14))),
                              width: w, height: h)
            path.appendRoundedRect(rect, xRadius: 13, yRadius: 13)
            mark.filled = true
            mark.note = string
        case "circle":
            // Enclose all four corners with one radius. Long, unmeasurable
            // rows get a local ring instead of obscuring most of the display.
            let diagonal = hypot(max(0,size.width),max(0,size.height))
            let padding = min(14,max(8,diagonal*0.15))
            let limit = min(152, min(area.width,area.height)-14)
            let d = min(limit,max(26,diagonal+padding))
            guard d > 0 else { return mark }
            let rect = NSRect(x: max(area.minX+6,min(area.maxX-d-6,p.x-d/2)),
                              y: max(area.minY+6,min(area.maxY-d-6,p.y-d/2)), width:d, height:d)
            mark.circle(rect)
        case "arrow":
            path.move(to: q(77,48))
            path.curve(to: q(4,4), controlPoint1: q(57,54), controlPoint2: q(26,37))
            path.move(to: q(8,24)); path.line(to: q(4,4)); path.line(to: q(22,12))
        default:
            path.move(to: p)
            for tip in [q(3,32),q(10,24),q(18,37),q(24,33),q(16,21),q(28,19)] {
                path.line(to: tip)
            }
            path.close()
            mark.filled = true
        }
        return mark
    }
}

private final class InkPanel: NSPanel {
    override var canBecomeKey: Bool { !ignoresMouseEvents }
    override var canBecomeMain: Bool { false }
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect { frameRect }
}

private final class InkCanvas: NSView {
    override var isFlipped: Bool { true }
    weak var owner: MootOverlay?
    var marks = [Mark]()
    private var stroke: Mark?
    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill(using: .copy)
        if owner?.isDrawing == true {
            // Completely transparent window pixels can pass mouse-down through.
            NSColor.black.withAlphaComponent(0.015).setFill()
            dirtyRect.fill()
        }
        for mark in marks where mark.bounds.intersects(dirtyRect) { mark.paint() }
    }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override var acceptsFirstResponder: Bool { true }
    override func resetCursorRects() {
        if owner?.isDrawing == true { addCursorRect(bounds, cursor: .crosshair) }
    }
    override func mouseDown(with event: NSEvent) {
        guard let owner, owner.isDrawing else { return }
        let p = convert(event.locationInWindow, from: nil)
        let mark = Mark()
        mark.path.move(to: p)
        mark.path.line(to: NSPoint(x: p.x+0.01, y: p.y+0.01))
        stroke = mark
        owner.add(mark, to: self)
    }
    override func mouseDragged(with event: NSEvent) {
        guard let stroke, owner?.isDrawing == true else { return }
        let p = convert(event.locationInWindow, from: nil)
        let start = stroke.path.currentPoint
        stroke.path.line(to: p)
        setNeedsDisplay(NSRect(x: min(start.x,p.x)-5, y: min(start.y,p.y)-5,
                               width: abs(p.x-start.x)+10, height: abs(p.y-start.y)+10))
    }
    override func mouseUp(with event: NSEvent) { mouseDragged(with: event); stroke = nil }
    override func rightMouseDown(with event: NSEvent) { owner?.finish() }
    override func cancelOperation(_ sender: Any?) { owner?.finish() }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { owner?.finish() } else { super.keyDown(with: event) }
    }
}

final class MootOverlay: NSObject {
    var onDismiss: ((String) -> Void)?
    private var canvases = [InkPanel]()
    private var order = [Mark]()
    private var timer: Timer?
    private var controls: NSPanel?
    private var keyMonitor: Any?
    private var hoverMonitor: Any?
    private var closeButton: NSPanel?
    private weak var hovered: Mark?
    private(set) var isDrawing = false
    var isVisible: Bool { !canvases.isEmpty }
    var markCount: Int { order.count }
    override init() {
        super.init()
        NotificationCenter.default.addObserver(self, selector: #selector(displayChanged(_:)), name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(displayChanged(_:)), name: NSWorkspace.activeSpaceDidChangeNotification, object: nil)
    }

    @objc private func displayChanged(_ note: Notification) { clear() }

    func handle(_ event: [String:Any]) {
        guard let kind = event["kind"] as? String else { return }
        let anchor = event["anchor"] as? String
        let previous = anchor.flatMap { id in order.first { $0.anchor == id } }
        if event["update"] as? Bool == true && previous == nil { return }
        switch kind {
        case "numbers":
            for item in order where item.badge != nil { remove(item,notify:false) }
            if !isDrawing { finish() }
            if let marks=event["marks"] as? [[String:Any]] {
                for var row in marks.prefix(9) {
                    row["kind"]="number"
                    handle(row)
                }
            }
        case "untrack":
            if let previous {
                remove(previous, notify: false)
                if !isDrawing { finish() }
            }
        case "clear": clear()
        case "undo": undo()
        case "draw": start()
        case "finish": finish()
        case "point", "arrow", "circle", "note", "diagram", "label", "number":
            guard let top = NSScreen.screens.first?.frame.maxY else { return }
            func number(_ key: String) -> CGFloat? {
                guard let n = event[key] as? NSNumber, n.doubleValue.isFinite else { return nil }
                return CGFloat(n.doubleValue)
            }
            let location: NSPoint
            if let x = number("x"), let y = number("y") {
                location = NSPoint(x:x, y:top-y)
            } else if event["x"] == nil && event["y"] == nil {
                location = NSEvent.mouseLocation
            } else { return }
            guard let display = NSScreen.screens.first(where: { NSMouseInRect(location, $0.frame, false) }) else { return }
            let text = (event["text"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if ["note","diagram","label"].contains(kind) && text.isEmpty { return }
            let layer = canvas(on: display)
            let point = NSPoint(x: location.x-display.frame.minX, y: display.frame.maxY-location.y)
            let size = NSSize(width: number("width") ?? 24, height: number("height") ?? 24)
            let mark = Mark.make(kind: kind, at: point, size: size, text: text, in: layer.bounds)
            if kind == "circle" { mark.ink = event["ink"] as? String }
            if let previous {
                if event["update"] as? Bool == true && layer.marks.contains(where:{ $0 === previous }) {
                    mark.follow(previous)
                }
                remove(previous, notify: false)
            }
            mark.anchor = anchor
            add(mark, to: layer)
            if previous != nil && !isDrawing { finish() }
        default: break
        }
    }

    private func canvas(on screen: NSScreen) -> InkCanvas {
        if let panel = canvases.first(where: { $0.frame == screen.frame }),
           let layer = panel.contentView as? InkCanvas { return layer }
        let panel = InkPanel(contentRect: screen.frame, styleMask: [.borderless,.nonactivatingPanel],
                             backing: .buffered, defer: false)
        panel.title = "Moot annotations"
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = true
        panel.level = NSWindow.Level(rawValue: NSWindow.Level.floating.rawValue-1)
        panel.collectionBehavior = [.fullScreenAuxiliary, .transient, .ignoresCycle]
        panel.setFrame(screen.frame, display: false)
        let layer = InkCanvas(frame: NSRect(origin: .zero, size: screen.frame.size))
        layer.setAccessibilityElement(false)
        layer.owner = self
        panel.contentView = layer
        canvases.append(panel)
        panel.orderFrontRegardless()
        return layer
    }

    private func animate() {
        let now = ProcessInfo.processInfo.systemUptime
        let reduce = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        var running = false
        for case let layer as InkCanvas in canvases.compactMap(\.contentView) {
            for mark in layer.marks where mark.animating {
                let dirty = mark.bounds
                if mark.advance(now,reduceMotion:reduce) { running = true }
                layer.setNeedsDisplay(dirty.union(mark.bounds))
            }
        }
        if !running { timer?.invalidate();timer=nil }
    }

    fileprivate func add(_ mark: Mark, to layer: InkCanvas) {
        if order.count >= 120 { remove(order[0]) }
        order.append(mark)
        layer.marks.append(mark)
        if mark.advance(ProcessInfo.processInfo.systemUptime,
                        reduceMotion:NSWorkspace.shared.accessibilityDisplayShouldReduceMotion), timer == nil {
            let clock = Timer(timeInterval:1/60,repeats:true) { [weak self] _ in self?.animate() }
            timer = clock
            RunLoop.main.add(clock, forMode:.common)
        }
        layer.setNeedsDisplay(mark.bounds)
        if !isDrawing { watchHover() }
    }
    private func remove(_ mark: Mark, notify: Bool = true) {
        if notify && mark.badge != nil { onDismiss?("numbers") }
        if notify, let anchor = mark.anchor { onDismiss?(anchor) }
        if mark === hovered { hideClose() }
        order.removeAll { $0 === mark }
        for case let layer as InkCanvas in canvases.compactMap(\.contentView) {
            if let i = layer.marks.firstIndex(where: { $0 === mark }) {
                layer.marks.remove(at: i)
                layer.setNeedsDisplay(mark.bounds)
            }
        }
    }
    @objc private func undo() {
        if let mark = order.last { remove(mark) }
        if order.isEmpty && !isDrawing { clear() }
    }

    // Only the small dismiss control receives clicks. The rest of the
    // display continues to belong to the app the user is working in.
    private func watchHover() {
        guard !order.isEmpty, hoverMonitor == nil else { return }
        hoverMonitor = NSEvent.addGlobalMonitorForEvents(matching: .mouseMoved) { [weak self] _ in
            self?.updateHover(at: NSEvent.mouseLocation)
        }
    }
    private func hideClose() {
        closeButton?.orderOut(nil)
        hovered = nil
    }
    private func stopHover() {
        if let monitor = hoverMonitor { NSEvent.removeMonitor(monitor); hoverMonitor = nil }
        hideClose()
        closeButton = nil
    }
    func updateHover(at point: NSPoint) {
        guard !isDrawing else { return }
        if let closeButton, closeButton.isVisible, closeButton.frame.insetBy(dx:-6,dy:-6).contains(point) { return }
        guard let panel = canvases.first(where:{ $0.frame.contains(point) }),
              let canvas = panel.contentView as? InkCanvas else { hideClose(); return }
        let location = NSPoint(x: point.x-panel.frame.minX, y: panel.frame.maxY-point.y)
        guard let target = canvas.marks.last(where:{ $0.bounds.insetBy(dx:-14,dy:-14).contains(location) })
        else { hideClose(); return }
        if target === hovered { return }
        let screen = panel.screen?.visibleFrame ?? panel.frame
        let x = panel.frame.minX + target.bounds.minX - 21
        let y = panel.frame.maxY - target.bounds.minY - 3
        let frame = NSRect(x:max(screen.minX,min(screen.maxX-24,x)), y:max(screen.minY,min(screen.maxY-24,y)),width:24,height:24)
        if closeButton == nil {
            let pop = NSPanel(contentRect:frame, styleMask:[.borderless,.nonactivatingPanel], backing:.buffered, defer:false)
            pop.title = "Remove annotation"
            pop.isOpaque = false
            pop.backgroundColor = .clear
            pop.hidesOnDeactivate = false
            pop.level = .floating
            pop.collectionBehavior = [.fullScreenAuxiliary,.transient,.ignoresCycle]
            let button = NSButton(image:NSImage(systemSymbolName:"xmark",accessibilityDescription:"Remove annotation")!,
                                  target:self, action:#selector(dismissMark))
            button.frame = NSRect(origin:.zero, size:frame.size)
            button.isBordered = false
            button.setAccessibilityLabel("Remove annotation")
            pop.contentView = MootPalette.glass(button,radius:12)
            closeButton = pop
        }
        hovered = target
        closeButton?.setFrame(frame,display:true)
        closeButton?.orderFrontRegardless()
    }
    @objc private func dismissMark() {
        if let target = hovered { remove(target) }
        if order.isEmpty { clear() }
    }

    private func start() {
        guard !isDrawing else { return }
        let displays = NSScreen.screens
        guard let active = displays.first(where: { $0.frame.contains(NSEvent.mouseLocation) }) ?? displays.first else { return }
        stopHover()
        isDrawing = true
        for screen in displays {
            let layer = canvas(on: screen)
            guard let panel = layer.window else { continue }
            panel.ignoresMouseEvents = false
            panel.invalidateCursorRects(for: layer)
            layer.needsDisplay = true
            if screen == active {
                panel.makeKey()
                panel.makeFirstResponder(layer)
            }
        }
        keyMonitor = NSEvent.addLocalMonitorForEvents(matching:[.keyDown]) { [weak self] event in
            guard let self, self.isDrawing, event.window is InkPanel || event.window === self.controls else { return event }
            if event.keyCode == 53 { self.finish(); return nil }
            if event.modifierFlags.contains(.command) && event.charactersIgnoringModifiers == "z" {
                self.undo(); return nil
            }
            return event
        }
        let area = active.visibleFrame
        let rect = NSRect(x: area.midX-131,y: area.maxY-58,width:262,height:44)
        let bar = NSPanel(contentRect: rect, styleMask: [.borderless,.nonactivatingPanel], backing: .buffered, defer: false)
        bar.title = "Moot drawing tools"
        bar.isOpaque = false
        bar.backgroundColor = .clear
        bar.isMovableByWindowBackground = true
        bar.hidesOnDeactivate = false
        bar.level = .floating
        bar.collectionBehavior = [.fullScreenAuxiliary,.transient,.ignoresCycle]
        let view = NSView(frame: NSRect(origin: .zero, size: rect.size))
        let commands: [(String,Selector)] = [("Undo", #selector(undo)), ("Clear", #selector(clear)), ("Done ⎋", #selector(finish))]
        for (i,item) in commands.enumerated() {
            let button = NSButton(title: item.0, target: self, action: item.1)
            button.bezelStyle = .rounded
            button.frame = NSRect(x: 10+i*82,y: 7,width:78,height:30)
            view.addSubview(button)
        }
        bar.contentView = MootPalette.glass(view, radius:22)
        controls = bar
        bar.orderFrontRegardless()
    }
    @objc fileprivate func finish() {
        if let monitor = keyMonitor { NSEvent.removeMonitor(monitor); keyMonitor = nil }
        controls?.orderOut(nil)
        controls = nil
        isDrawing = false
        for panel in canvases {
            panel.ignoresMouseEvents = true
            panel.resignKey()
            if let layer = panel.contentView {
                panel.invalidateCursorRects(for: layer)
                layer.needsDisplay = true
            }
        }
        canvases.removeAll {
            if ($0.contentView as? InkCanvas)?.marks.isEmpty != false {
                $0.orderOut(nil)
                return true
            }
            return false
        }
        if order.isEmpty { stopHover() } else { watchHover() }
    }
    @objc private func clear() {
        if order.contains(where:{$0.badge != nil}) { onDismiss?("numbers") }
        for mark in order {
            if let anchor = mark.anchor { onDismiss?(anchor) }
        }
        order.removeAll()
        for case let layer as InkCanvas in canvases.compactMap(\.contentView) { layer.marks.removeAll() }
        finish()
    }
    deinit {
        timer?.invalidate()
        stopHover()
        if let monitor = keyMonitor { NSEvent.removeMonitor(monitor) }
        controls?.orderOut(nil)
        for panel in canvases { panel.orderOut(nil) }
    }
}
