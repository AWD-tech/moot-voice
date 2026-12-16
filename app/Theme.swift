import AppKit

// Dark and light action colors from the original Moot app.
enum MootPalette {
    static func adaptive(_ dark:Int, _ light:Int) -> NSColor {
        NSColor(name:nil) { a in
            let rgb = a.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua ? dark : light
            return NSColor(srgbRed:CGFloat(rgb>>16)/255,green:CGFloat(rgb>>8 & 255)/255,blue:CGFloat(rgb & 255)/255,alpha:1)
        }
    }
    static let ink = adaptive(0xf5f5f5,0x12151c)
    static let onAccent = adaptive(0x161616,0xf7f8fb)
    static let pill = adaptive(0xffffff,0x000000).withAlphaComponent(0.105)
    static func glass(_ content:NSView, radius:CGFloat) -> NSView {
        let glass=NSGlassEffectView(frame:content.bounds)
        glass.style = .regular
        glass.cornerRadius=radius
        glass.contentView=content
        // Keep the key panel's rectangular backing outside the glass silhouette.
        let host = NSView(frame: content.bounds)
        host.wantsLayer = true
        host.layer?.cornerRadius = radius
        host.layer?.cornerCurve = .continuous
        host.layer?.masksToBounds = true
        glass.autoresizingMask = [.width, .height]
        host.addSubview(glass)
        return host
    }
}
