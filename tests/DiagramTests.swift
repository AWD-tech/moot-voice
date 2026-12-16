import AppKit

@main enum DiagramTests {
    static func main() throws {
        _ = NSApplication.shared
        let area = NSRect(x:0,y:0,width:680,height:250)
        let flow = InkDiagram(kind:"diagram",text:"Draft → Review → Publish",
                              at:NSPoint(x:90,y:45),in:area)
        precondition(flow.nodes.count==3 && !flow.vertical)
        precondition(flow.nodes[0].maxX < flow.nodes[1].minX)
        let label = InkDiagram(kind:"label",text:"Current → next",at:NSPoint(x:90,y:120),in:area)
        precondition(label.nodes.count==1 && label.labels==["Current → next"])
        let side = NSRect(x:-390,y:-700,width:390,height:700)
        for point in [NSPoint(x:-390,y:-700),NSPoint(x:0,y:0)] {
            let long = InkDiagram(kind:"diagram",text:"Review draft → Sign agreement → File copy → Archive",
                                  at:point,in:side)
            precondition(long.vertical && long.nodes.count==4 && side.contains(long.bounds))
            for (a,b) in zip(long.nodes,long.nodes.dropFirst()) {
                precondition(a.maxY < b.minY && side.contains(a) && side.contains(b))
            }
        }
        let image = NSImage(size:area.size)
        image.lockFocusFlipped(true)
        flow.paint()
        label.paint()
        image.unlockFocus()
        let bitmap = NSBitmapImageRep(data:image.tiffRepresentation!)!
        precondition(bitmap.pixelsWide>=680 && bitmap.pixelsHigh>=250)
        try bitmap.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:".build/diagram-test.png"))
        print("Diagram labels, arrows, display edges and offscreen painting passed.")
    }
}
