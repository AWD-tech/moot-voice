import AppKit
// A disposable sRGB graphic with a flat color and a large, independently
// known text value. It is never supplied to the reader as a file.
let target=URL(fileURLWithPath:CommandLine.arguments[1])
let image=NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:900,pixelsHigh:580,bitsPerSample:8,
    samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.calibratedRGB,bytesPerRow:0,bitsPerPixel:0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:image)!
NSColor(srgbRed:0.125,green:0.51,blue:0.69,alpha:1).setFill()
NSRect(x:0,y:0,width:900,height:580).fill()
for (i,text) in ["Meeting time: 9 AM","Project name: Plum Rainbow","Invoice total: $42.30"].enumerated(){
    let attributes:[NSAttributedString.Key:Any]=[.foregroundColor:NSColor.white,.font:NSFont.systemFont(ofSize:41,weight:.bold)]
    (text as NSString).draw(at:NSPoint(x:90,y:[450,100,40][i]),withAttributes:attributes)
}
NSGraphicsContext.restoreGraphicsState()
try image.retagging(with:.sRGB)!.representation(using:.png,properties:[:])!.write(to:target)
