import AppKit

private final class Stub: AccessSource {
    var checks: [Grant] = [.available, .settings, .restricted]
    var requests = [Access]()
    func check(_ access: Access) -> Grant { checks[access.rawValue] }
    func request(_ access: Access, refresh: @escaping () -> Void) {
        requests.append(access)
        checks[access.rawValue] = .allowed
        refresh()
    }
}
@main
enum PermissionTests {
    static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let source = Stub()
        let view = PermissionPane(source: source)
        let host = NSWindow(contentRect:view.bounds, styleMask:[.borderless], backing:.buffered, defer:false)
        host.contentView = MootPalette.glass(view, radius:20)
        func capture(_ name: String) {
            let root = view
            host.displayIfNeeded()
            root.layoutSubtreeIfNeeded()
            let rep = root.bitmapImageRepForCachingDisplay(in:root.bounds)!
            root.cacheDisplay(in:root.bounds, to:rep)
            try! rep.representation(using:.png, properties:[:])!.write(to:URL(fileURLWithPath:".build/\(name).png"))
        }
        precondition(source.requests.isEmpty)
        precondition(view.buttons.map(\.title) == ["Allow","Open Settings","Restricted"])
        precondition(!view.buttons[2].isEnabled && !view.reopen.isHidden)
        capture("permissions")
        var didReopen = false
        view.onReopen = { didReopen = true }
        view.reopen.performClick(nil)
        precondition(didReopen)
        view.buttons[0].performClick(nil)
        view.buttons[1].performClick(nil)
        precondition(source.requests == [.microphone,.screen])
        source.checks[2] = .available
        view.refresh()
        view.buttons[2].performClick(nil)
        precondition(source.requests == [.microphone,.screen,.control])
        precondition(view.buttons.allSatisfy { !$0.isEnabled && $0.title == "Allowed" })
        precondition(view.done.title == "Done" && view.reopen.isHidden)
        capture("permissions-ready")
        source.checks[0] = .settings
        view.refresh()
        precondition(view.buttons[0].isEnabled && view.done.title == "Continue for now")
        var closed = false
        view.onFinish = { closed = true }
        view.done.performClick(nil)
        precondition(closed)
        print("Permission setup passed with simulated macOS states.")
    }
}
