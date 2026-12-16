import AppKit

// Mark coordinates are in Quartz points (top-left origin), just like AX and OCR.
// Each canvas is flipped, so Retina displays need translation only, never scaling.
private final class Mark {
    let path = NSBezierPath()
    var note: NSAttributedString?
    var filled = false
    var bounds: NSRect { path.bounds.insetBy(dx: -5, dy: -5) }

    func paint() {
        path.lineJoinStyle = .round
        path.lineCapStyle = .round
        NSColor.black.withAlphaComponent(0.88).set()
        path.lineWidth = filled ? 3 : 7
        path.stroke()
        NSColor(white: 0.97, alpha: 1).set()
        if filled { path.fill() }
        else { path.lineWidth = 3.5; path.stroke() }
        if let note { note.draw(in: path.bounds.insetBy(dx: 13, dy: 9)) }
    }

    static func make(kind: String, at p: NSPoint, size: NSSize, text: String, in area: NSRect) -> Mark {
        let mark = Mark()
        let path = mark.path
        // Reflect callouts toward available space near display edges.
        let dx: CGFloat = p.x > area.midX ? -1 : 1
        let dy: CGFloat = p.y > area.midY ? -1 : 1
        func q(_ x: CGFloat, _ y: CGFloat) -> NSPoint {
            NSPoint(x: p.x + dx * x, y: p.y + dy * y)
        }
        switch kind {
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
            let w = min(area.width-12, max(40, size.width+24))
            let h = min(area.height-12, max(40, size.height+24))
            let rect = NSRect(x: max(area.minX+6,min(area.maxX-w-6,p.x-w/2)),
                              y: max(area.minY+6,min(area.maxY-h-6,p.y-h/2)), width: w, height: h)
            path.appendOval(in: rect)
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
    private var canvases = [InkPanel]()
    private var order = [Mark]()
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
        switch kind {
        case "clear": clear()
        case "undo": undo()
        case "draw": start()
        case "finish": finish()
        case "point", "arrow", "circle", "note":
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
            if kind == "note" && text.isEmpty { return }
            let layer = canvas(on: display)
            let point = NSPoint(x: location.x-display.frame.minX, y: display.frame.maxY-location.y)
            let size = NSSize(width: number("width") ?? 84, height: number("height") ?? 50)
            let mark = Mark.make(kind: kind, at: point, size: size, text: text, in: layer.bounds)
            add(mark, to: layer)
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
        layer.owner = self
        panel.contentView = layer
        canvases.append(panel)
        panel.orderFrontRegardless()
        return layer
    }

    fileprivate func add(_ mark: Mark, to layer: InkCanvas) {
        if order.count >= 120 { remove(order[0]) }
        order.append(mark)
        layer.marks.append(mark)
        layer.setNeedsDisplay(mark.bounds)
        if !isDrawing { watchHover() }
    }
    private func remove(_ mark: Mark) {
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
        order.removeAll()
        for case let layer as InkCanvas in canvases.compactMap(\.contentView) { layer.marks.removeAll() }
        finish()
    }
    deinit {
        stopHover()
        if let monitor = keyMonitor { NSEvent.removeMonitor(monitor) }
        controls?.orderOut(nil)
        for panel in canvases { panel.orderOut(nil) }
    }
}
