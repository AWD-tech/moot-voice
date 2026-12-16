import AppKit

@MainActor
final class ScriptedWindows: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var windows: [NSWindow] = []
    private var announcedReady = false
    private var reopened = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 50) {
            NSApp.terminate(nil)
        }

        NSWindow.allowsAutomaticWindowTabbing = false
        for title in ["One", "Two"] {
            let window = NSWindow(
                contentRect: NSRect(x: 0, y: 0, width: 380, height: 240),
                styleMask: [.titled, .closable, .miniaturizable, .resizable],
                backing: .buffered, defer: false
            )
            window.title = title
            // AppKit can classify bare fixture windows as dialogs. Both are
            // regular, nonmodal windows that support independent minimization.
            window.setAccessibilitySubrole(.standardWindow)
            window.isRestorable = false
            window.isReleasedWhenClosed = false
            window.delegate = self
            window.center()
            if title == "Two" {
                window.setFrameOrigin(NSPoint(x: window.frame.minX + 60, y: window.frame.minY - 60))
            }
            windows.append(window)
            window.makeKeyAndOrderFront(nil)
        }

        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
            for window in self.windows {
                window.miniaturize(nil)
            }
        }
    }

    private var bothMinimized: Bool {
        windows.count == 2 && windows.allSatisfy { $0.isMiniaturized }
    }

    func windowDidMiniaturize(_ notification: Notification) {
        guard !announcedReady, bothMinimized else { return }
        announcedReady = true
        let status = "READY pid=\(ProcessInfo.processInfo.processIdentifier) One=minimized Two=minimized\n"
        FileHandle.standardOutput.write(Data(status.utf8))
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if bothMinimized {
            // The first "show" lets the app choose Two. Another generic
            // reopen would pick One, exposing a lost reference to Two.
            let chosen = windows[reopened ? 0 : 1]
            reopened = true
            chosen.deminiaturize(nil)
            chosen.makeKeyAndOrderFront(nil)
        }
        return false
    }
}

let app = NSApplication.shared
let delegate = ScriptedWindows()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
