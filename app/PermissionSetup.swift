import AppKit
import AVFoundation
import ApplicationServices

enum Access: Int, CaseIterable {
    case microphone, screen, control
    var name: String { ["Microphone", "Screen recording", "Accessibility"][rawValue] }
    var detail: String {
        ["Transcribe speech when you tap the mic.",
         "Read the front window and point to labels.",
         "Find controls and perform actions you request."][rawValue]
    }
    var symbol: String { ["mic", "macwindow", "cursorarrow.click"][rawValue] }
    var pane: String { ["Microphone", "ScreenCapture", "Accessibility"][rawValue] }
}

enum Grant { case allowed, available, settings, restricted }

protocol AccessSource {
    func check(_ access: Access) -> Grant
    func request(_ access: Access, refresh: @escaping () -> Void)
}

final class MacAccess: AccessSource {
    private var attempted = Set<Access>()
    func check(_ access: Access) -> Grant {
        switch access {
        case .microphone:
            switch AVCaptureDevice.authorizationStatus(for: .audio) {
            case .authorized: return .allowed
            case .notDetermined: return .available
            case .restricted: return .restricted
            default: return .settings
            }
        case .screen:
            if CGPreflightScreenCaptureAccess() { return .allowed }
        case .control:
            if AXIsProcessTrusted() { return .allowed }
        }
        return attempted.contains(access) ? .settings : .available
    }

    func request(_ access: Access, refresh: @escaping () -> Void) {
        switch check(access) {
        case .allowed, .restricted:
            refresh()
            return
        case .settings:
            openSettings(access)
        case .available:
            attempted.insert(access)
            switch access {
            case .microphone:
                AVCaptureDevice.requestAccess(for: .audio) { _ in
                    DispatchQueue.main.async { refresh() }
                }
                return
            case .screen:
                if !CGRequestScreenCaptureAccess() { openSettings(access) }
            case .control:
                let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
                _ = AXIsProcessTrustedWithOptions([key: true] as CFDictionary)
            }
        }
        refresh()
    }

    private func openSettings(_ access: Access) {
        let base = "x-apple.systempreferences:com.apple.preference.security?Privacy_"
        if let url = URL(string: base + access.pane) { NSWorkspace.shared.open(url) }
    }
}

final class PermissionPane: NSView {
    private let source: AccessSource
    private(set) var buttons = [NSButton]()
    private(set) var done = NSButton(title: "Continue", target: nil, action: nil)
    private(set) var reopen = NSButton(title: "Reopen Moot", target: nil, action: nil)
    private let hint = NSTextField(wrappingLabelWithString: "")
    var onFinish: (() -> Void)?
    var onReopen: (() -> Void)?

    init(source: AccessSource) {
        self.source = source
        super.init(frame: NSRect(x: 0, y: 0, width: 516, height: 416))
        func label(_ value: String, _ x: CGFloat, _ y: CGFloat, _ size: CGFloat, bold: Bool = false) {
            let field = NSTextField(labelWithString: value)
            field.font = .systemFont(ofSize: size, weight: bold ? .semibold : .regular)
            field.textColor = bold ? .labelColor : .secondaryLabelColor
            field.sizeToFit()
            field.setFrameOrigin(NSPoint(x: x, y: y))
            addSubview(field)
        }
        label("Set up Moot", 24, 359, 25, bold: true)
        label("Choose what Moot can do. You can change this in Settings later.", 24, 333, 13)
        for access in Access.allCases {
            let y = CGFloat(269 - access.rawValue * 64)
            let symbol = NSImageView(frame: NSRect(x: 27, y: y + 6, width: 25, height: 25))
            symbol.image = NSImage(systemSymbolName: access.symbol, accessibilityDescription: nil)
            symbol.symbolConfiguration = .init(pointSize: 19, weight: .medium)
            symbol.contentTintColor = .labelColor
            addSubview(symbol)
            label(access.name, 64, y + 19, 14, bold: true)
            label(access.detail, 64, y - 1, 12)
            let b = NSButton(title: "Allow", target: self, action: #selector(grant(_:)))
            b.frame = NSRect(x: 365, y: y + 1, width: 129, height: 34)
            b.tag = access.rawValue
            buttons.append(b)
            addSubview(b)
        }
        hint.frame = NSRect(x: 26, y: 66, width: 464, height: 46)
        hint.font = .systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        addSubview(hint)
        reopen.frame = NSRect(x: 19, y: 18, width: 132, height: 36)
        reopen.target = self
        reopen.action = #selector(relaunch)
        addSubview(reopen)
        done.frame = NSRect(x: 327, y: 18, width: 170, height: 36)
        done.keyEquivalent = "\r"
        done.target = self
        done.action = #selector(finish)
        addSubview(done)
        refresh()
    }
    required init?(coder: NSCoder) { fatalError() }

    @objc private func grant(_ sender: NSButton) {
        guard let kind = Access(rawValue: sender.tag), sender.isEnabled else { return }
        source.request(kind) { [weak self] in self?.refresh() }
    }
    @objc private func finish() { onFinish?() }
    @objc private func relaunch() { onReopen?() }

    func refresh() {
        var complete = true
        for access in Access.allCases {
            let button = buttons[access.rawValue]
            let state = source.check(access)
            switch state {
            case .allowed: button.title = "Allowed"
            case .available: button.title = "Allow"
            case .settings: button.title = "Open Settings"
            case .restricted: button.title = "Restricted"
            }
            button.isEnabled = state == .available || state == .settings
            button.setAccessibilityLabel("\(button.title) · \(access.name)")
            if state != .allowed { complete = false }
        }
        done.title = complete ? "Done" : "Continue for now"
        reopen.isHidden = complete
        hint.stringValue = complete
            ? "You’re ready. The microphone and screen watcher stay off until you turn them on."
            : "In Privacy & Security, turn on Moot for each feature you want. If a switch is on but this window hasn’t updated, reopen Moot."
    }
}

final class PermissionSetup: NSObject, NSWindowDelegate {
    private let source = MacAccess()
    private var window: NSWindow?
    private var timer: Timer?
    private let key = "permissionSetupShown"
    var onReopen: (() -> Void)?

    func firstRun() {
        if UserDefaults.standard.bool(forKey: key) { return }
        if Access.allCases.contains(where: { source.check($0) != .allowed }) { show() }
        else { UserDefaults.standard.set(true, forKey: key) }
    }

    func show() {
        if let window {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            return
        }
        let content = PermissionPane(source: source)
        let panel = NSWindow(contentRect: content.bounds, styleMask: [.titled, .closable, .fullSizeContentView],
                             backing: .buffered, defer: false)
        panel.title = "Moot Permissions"
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.isReleasedWhenClosed = false
        panel.contentView = MootPalette.glass(content, radius: 20)
        panel.delegate = self
        content.onFinish = { [weak panel] in panel?.close() }
        content.onReopen = { [weak self] in self?.onReopen?() }
        panel.center()
        window = panel
        panel.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak content] _ in
            content?.refresh()
        }
    }

    func windowWillClose(_ notification: Notification) {
        timer?.invalidate()
        timer = nil
        window = nil
        UserDefaults.standard.set(true, forKey: key)
    }
}
