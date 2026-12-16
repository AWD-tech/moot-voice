import AppKit

/// One click-through ink mark, in the current display's flipped point space.
/// Strings are plain text. Embedded actions and URLs have no behavior.
struct InkDiagram {
    let labels: [String]
    let nodes: [NSRect]
    let bounds: NSRect
    let vertical: Bool
    private let text: [NSAttributedString]

    init(kind: String, text: String, at pointer: NSPoint, in area: NSRect) {
        let parts = kind == "label" ? [text] : text.components(separatedBy: " → ")
        labels = parts.prefix(6).map { String($0.prefix(kind == "label" ? 56 : 32)) }
        let font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        style.lineBreakMode = .byCharWrapping
        let strings = labels.map { NSAttributedString(string: $0, attributes: [
            .font: font, .foregroundColor: NSColor.black, .paragraphStyle: style
        ]) }
        self.text = strings
        // Leave the menu bar, the dock and a margin for the dismiss button.
        let safe = area.insetBy(dx: min(18,area.width/10), dy: min(44,area.height/10))
        let widths = strings.map { min(safe.width, min(320, max(48, ceil($0.size().width)+26))) }
        let count = CGFloat(strings.count)
        let gap: CGFloat = min(33, safe.height / (count*2))
        let line = widths.reduce(0,+) + (count-1)*gap
        let stack = line > min(620,safe.width)
        vertical = stack
        let widest = widths.max() ?? 48
        let heights = zip(strings, widths).map { string, width -> CGFloat in
            let maxWidth = max(1, (stack ? widest : width) - 22)
            let box = string.boundingRect(with: NSSize(width:maxWidth,height:1000),
                options: [.usesLineFragmentOrigin,.usesFontLeading])
            return max(33,ceil(box.height)+14)
        }
        let height = min(heights.max() ?? 33, stack ? (safe.height-(count-1)*gap)/count : safe.height)
        let w = stack ? widest : line
        let h = stack ? count*height+(count-1)*gap : height
        func position(_ p: CGFloat, _ size: CGFloat, _ low: CGFloat, _ high: CGFloat) -> CGFloat {
            let origin = p+size+17 <= high ? p+17 : p-size-17
            return max(low,min(origin,high-size))
        }
        let x = position(pointer.x,w,safe.minX,safe.maxX)
        let y = position(pointer.y,h,safe.minY,safe.maxY)
        bounds = NSRect(x:x,y:y,width:w,height:h)
        var cursor = x
        nodes = widths.enumerated().map { index, width in
            defer { cursor += width+gap }
            return NSRect(x:stack ? x : cursor, y:y+(stack ? CGFloat(index)*(height+gap) : 0),
                          width:stack ? widest : width,height:height)
        }
    }

    func paint() {
        let ink = NSColor.black.withAlphaComponent(0.89)
        let paper = NSColor(white:0.97,alpha:1)
        for (a,b) in zip(nodes,nodes.dropFirst()) {
            let arrow = NSBezierPath()
            arrow.lineJoinStyle = .round
            arrow.lineCapStyle = .round
            let tip = vertical ? NSPoint(x:b.midX,y:b.minY-6) : NSPoint(x:b.minX-6,y:b.midY)
            let stem = vertical ? NSPoint(x:a.midX,y:a.maxY+5) : NSPoint(x:a.maxX+5,y:a.midY)
            arrow.move(to:stem)
            arrow.line(to:tip)
            for side: CGFloat in [-5,5] {
                arrow.move(to:tip)
                arrow.line(to:NSPoint(x:tip.x+(vertical ? side : -7),y:tip.y+(vertical ? -7 : side)))
            }
            ink.setStroke()
            arrow.lineWidth = 5.5
            arrow.stroke()
            paper.setStroke()
            arrow.lineWidth = 2.5
            arrow.stroke()
        }
        for (rect,label) in zip(nodes,text) {
            let pill = NSBezierPath(roundedRect:rect,xRadius:15,yRadius:15)
            ink.setStroke()
            pill.lineWidth = 3
            pill.stroke()
            paper.setFill()
            pill.fill()
            let box = rect.insetBy(dx:11,dy:5)
            let options: NSString.DrawingOptions = [.usesLineFragmentOrigin,.usesFontLeading,.truncatesLastVisibleLine]
            let height = min(box.height,ceil(label.boundingRect(with:box.size,options:options).height))
            label.draw(with:NSRect(x:box.minX,y:box.midY-height/2,width:box.width,height:height),
                       options:options)
        }
    }
}
