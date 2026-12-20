import Foundation
import Security
#if canImport(MootCoreDevice)
import MootCoreDevice
#endif

public enum CoreDeviceError: Error, LocalizedError, Equatable {
    case unavailableOnPlatform
    case notPaired
    case notConnected
    case bridgeError(String)
    case invalidPayload

    public var errorDescription: String? {
        switch self {
        case .unavailableOnPlatform:
            return "On-device CoreDevice requires an iOS build linked with MootCoreDevice."
        case .notPaired:
            return "Pair this iPhone in Developer Mode first."
        case .notConnected:
            return "Connect Standalone Phone Control before running actions."
        case .bridgeError(let msg):
            return msg
        case .invalidPayload:
            return "CoreDevice returned an unreadable response."
        }
    }
}

public struct PairingStartReceipt: Sendable, Equatable {
    public let identifier: String
    public let port: UInt16
    public let txt: [(String, String)]

    public static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.identifier == rhs.identifier && lhs.port == rhs.port
            && lhs.txt.count == rhs.txt.count
            && zip(lhs.txt, rhs.txt).allSatisfy { $0.0 == $1.0 && $0.1 == $1.1 }
    }
}

public enum PairingPollState: Sendable, Equatable {
    case idle
    case waiting
    case connected
    case code(String)
    case paired(plistBase64: String, peerID: String)
    case failed(String)
}

/// Device-only Keychain storage for the Ed25519-verified CoreDevice pairing plist.
public enum CoreDevicePairingStore {
    private static let service = "org.mootvoice.mobile.coredevice"
    private static let plistAccount = "pairing-plist-b64"
    private static let peerAccount = "pairing-peer-id"

    private static func query(account: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrSynchronizable as String: false,
        ]
    }

    public static func load() -> (plistBase64: String, peerID: String)? {
        #if MOOT_SMOKE || targetEnvironment(macCatalyst)
        return nil
        #else
        guard let plist = read(account: plistAccount), !plist.isEmpty else { return nil }
        let peer = read(account: peerAccount) ?? "iPhone"
        return (plist, peer)
        #endif
    }

    @discardableResult
    public static func save(plistBase64: String, peerID: String) -> Bool {
        #if MOOT_SMOKE || targetEnvironment(macCatalyst)
        return false
        #else
        return write(plistBase64, account: plistAccount) && write(peerID, account: peerAccount)
        #endif
    }

    public static func clear() {
        #if !MOOT_SMOKE && !targetEnvironment(macCatalyst)
        SecItemDelete(query(account: plistAccount) as CFDictionary)
        SecItemDelete(query(account: peerAccount) as CFDictionary)
        #endif
    }

    private static func read(account: String) -> String? {
        var q = query(account: account)
        q[kSecReturnData as String] = true
        var item: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &item) == errSecSuccess,
              let data = item as? Data
        else { return nil }
        return String(data: data, encoding: .utf8)
    }

    private static func write(_ value: String, account: String) -> Bool {
        var attrs = query(account: account)
        attrs[kSecValueData as String] = Data(value.utf8)
        attrs[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        let status = SecItemAdd(attrs as CFDictionary, nil)
        if status == errSecDuplicateItem {
            return SecItemUpdate(query(account: account) as CFDictionary, [kSecValueData as String: Data(value.utf8)] as CFDictionary) == errSecSuccess
        }
        return status == errSecSuccess
    }
}

/// Advertises `_remotepairing-pairable-host._tcp` locally while owner-initiated iOS 27 pairing is active.
@MainActor
final class PairingBonjourAdvertiser: NSObject, NetServiceDelegate {
    private var service: NetService?

    func publish(identifier: String, port: UInt16, txt: [(String, String)]) {
        stop()
        let netService = NetService(domain: "local.", type: "_remotepairing-pairable-host._tcp.", name: identifier, port: Int32(port))
        var dict: [String: Data] = [:]
        for (k, v) in txt {
            dict[k] = Data(v.utf8)
        }
        netService.setTXTRecord(NetService.data(fromTXTRecord: dict))
        netService.delegate = self
        netService.publish()
        self.service = netService
    }

    func stop() {
        service?.stop()
        service = nil
    }
}

/// Production `PhoneDriver` backed by the standalone Rust `MootCoreDevice` staticlib.
/// Runs all CoreDevice RSD calls (screenshots, taps, swipes, HID typing, Home, app launch)
/// directly over the embedded loopback VPN tunnel (`10.7.0.1:49152`) without XCUITest.
public actor CoreDevicePhoneDriver: PhoneDriver {
    public private(set) var screenWidth: Int = 0
    public private(set) var screenHeight: Int = 0

    public init() {}

    public static var isNativeLinked: Bool {
        #if canImport(MootCoreDevice)
        return moot_cd_abi_version() == 1
        #else
        return false
        #endif
    }

    public var isInputReady: Bool {
        #if canImport(MootCoreDevice)
        return moot_cd_is_connected()
        #else
        return false
        #endif
    }

    public func startPairing(hostName: String = "Moot") async throws -> PairingStartReceipt {
        #if canImport(MootCoreDevice)
        let json = try await callJSON {
            hostName.withCString { moot_cd_pair_start_json($0) }
        }
        guard json["ok"] as? Bool == true,
              let identifier = json["identifier"] as? String,
              let portNum = json["port"] as? Int,
              let rawTxt = json["txt"] as? [[String]]
        else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Failed to start pairing")
        }
        let pairs = rawTxt.compactMap { entry -> (String, String)? in
            guard entry.count == 2 else { return nil }
            return (entry[0], entry[1])
        }
        return PairingStartReceipt(identifier: identifier, port: UInt16(clamping: portNum), txt: pairs)
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func pollPairing() async -> PairingPollState {
        #if canImport(MootCoreDevice)
        guard let json = try? await callJSON({ moot_cd_pair_poll_json() }),
              let state = json["state"] as? String
        else { return .idle }
        switch state {
        case "waiting": return .waiting
        case "connected": return .connected
        case "code":
            return .code((json["pin"] as? String) ?? "")
        case "paired":
            let plist = (json["pairing_plist_b64"] as? String) ?? ""
            let peer = (json["peer_id"] as? String) ?? "iPhone"
            return .paired(plistBase64: plist, peerID: peer)
        case "failed":
            return .failed((json["error"] as? String) ?? "Pairing failed")
        default:
            return .idle
        }
        #else
        return .failed(CoreDeviceError.unavailableOnPlatform.localizedDescription)
        #endif
    }

    public func cancelPairing() async {
        #if canImport(MootCoreDevice)
        moot_cd_pair_cancel()
        #endif
    }

    public func connect(plistBase64: String, configuration: TunnelConfiguration = .standard) async throws {
        #if canImport(MootCoreDevice)
        let json = try await callJSON {
            plistBase64.withCString { plistPtr in
                configuration.deviceAddress.withCString { ipPtr in
                    moot_cd_connect_json(plistPtr, ipPtr, configuration.remotePairingPort)
                }
            }
        }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "CoreDevice connect failed")
        }
        screenWidth = (json["width"] as? Int) ?? 0
        screenHeight = (json["height"] as? Int) ?? 0
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func disconnect() async {
        #if canImport(MootCoreDevice)
        await Task.detached(priority: .userInitiated) {
            moot_cd_disconnect()
        }.value
        #endif
    }

    public func captureFrame() async throws -> PhoneFrame {
        #if canImport(MootCoreDevice)
        let json = try await callJSON { moot_cd_capture_png_json() }
        guard json["ok"] as? Bool == true,
              let width = json["width"] as? Int,
              let height = json["height"] as? Int,
              let sha256 = json["sha256"] as? String,
              let pngB64 = json["png_b64"] as? String,
              let pngData = Data(base64Encoded: pngB64)
        else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Screenshot capture failed")
        }
        screenWidth = width
        screenHeight = height
        return PhoneFrame(
            width: width,
            height: height,
            orientation: width <= height ? "portrait" : "landscape",
            capturedAt: ProcessInfo.processInfo.systemUptime,
            pngData: pngData,
            contentHash: sha256
        )
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func openApp(bundleID: String) async throws {
        #if canImport(MootCoreDevice)
        let json = try await callJSON {
            bundleID.withCString { moot_cd_open_app_json($0) }
        }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Failed to open \(bundleID)")
        }
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func tap(x: Double, y: Double) async throws {
        #if canImport(MootCoreDevice)
        let json = try await callJSON { moot_cd_tap_json(x, y) }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Tap failed")
        }
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func swipe(fromX: Double, fromY: Double, toX: Double, toY: Double, duration: Double) async throws {
        #if canImport(MootCoreDevice)
        let ms = UInt32(max(150, min(2000, Int((duration * 1000).rounded()))))
        let json = try await callJSON { moot_cd_swipe_json(fromX, fromY, toX, toY, ms) }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Swipe failed")
        }
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func typeText(_ text: String, submit: Bool) async throws {
        #if canImport(MootCoreDevice)
        let json = try await callJSON {
            text.withCString { moot_cd_type_text_json($0, submit) }
        }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Type text failed")
        }
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func pressHome() async throws {
        #if canImport(MootCoreDevice)
        let json = try await callJSON { moot_cd_press_home_json() }
        guard json["ok"] as? Bool == true else {
            throw CoreDeviceError.bridgeError((json["error"] as? String) ?? "Home press failed")
        }
        #else
        throw CoreDeviceError.unavailableOnPlatform
        #endif
    }

    public func releaseAll() async {
        #if canImport(MootCoreDevice)
        _ = try? await callJSON { moot_cd_release_all_json() }
        #endif
    }

    #if canImport(MootCoreDevice)
    private func callJSON(_ work: @escaping @Sendable () -> UnsafeMutablePointer<CChar>?) async throws -> [String: Any] {
        let text: String = try await Task.detached(priority: .userInitiated) {
            guard let ptr = work() else { throw CoreDeviceError.invalidPayload }
            defer { moot_cd_free_string(ptr) }
            return String(cString: ptr)
        }.value
        guard let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            throw CoreDeviceError.invalidPayload
        }
        return obj
    }
    #endif
}
