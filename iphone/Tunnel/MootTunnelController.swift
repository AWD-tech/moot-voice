import Combine
import Foundation
#if os(iOS) && !targetEnvironment(macCatalyst) && !MOOT_TUNNEL_EXTENSION
@preconcurrency import NetworkExtension
#endif

/// Observable lifecycle state of the embedded Moot packet tunnel.
public enum TunnelState: Equatable, Sendable {
    case disconnected
    case connecting
    case connected
    case disconnecting
    case failed(String)

    public var isConnected: Bool {
        self == .connected
    }
}

#if !MOOT_TUNNEL_EXTENSION
/// Host-app controller that creates, updates, starts, monitors, and stops the Moot packet tunnel.
@MainActor
public final class MootTunnelController: ObservableObject {
    nonisolated public static let defaultProviderBundleIdentifier = "org.mootvoice.mobile.tunnel"
    nonisolated public static let defaultDisplayName = "Moot Local Tunnel"

    public let providerBundleIdentifier: String
    public let displayName: String

    @Published public private(set) var state: TunnelState = .disconnected

    private var busy = false
    private var cancelled = false

    #if os(iOS) && !targetEnvironment(macCatalyst)
    private var manager: NETunnelProviderManager?
    private var statusObserver: NotificationObserverToken?
    #else
    private var simulatedConfiguration: TunnelConfiguration?
    #endif

    public init(
        providerBundleIdentifier: String = MootTunnelController.defaultProviderBundleIdentifier,
        displayName: String = MootTunnelController.defaultDisplayName
    ) {
        self.providerBundleIdentifier = providerBundleIdentifier
        self.displayName = displayName
    }

    #if os(iOS) && !targetEnvironment(macCatalyst)
    public func connect(configuration: TunnelConfiguration = .standard) async throws {
        guard !busy else { throw TunnelError.operationInProgress }
        guard !providerBundleIdentifier.isEmpty else {
            state = .failed(TunnelError.invalidConfiguration.localizedDescription)
            throw TunnelError.invalidConfiguration
        }

        busy = true
        cancelled = false
        state = .connecting
        defer { busy = false }

        do {
            let managers = try await NETunnelProviderManager.loadAllFromPreferences()
            try checkCancellation()

            let matching = managers.filter {
                ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier
                    == providerBundleIdentifier
            }
            guard matching.count <= 1 else {
                throw TunnelError.invalidConfiguration
            }

            let manager = matching.first ?? NETunnelProviderManager()
            attachManager(manager)

            let existingProtocol = manager.protocolConfiguration as? NETunnelProviderProtocol
            let existingConfig = TunnelConfiguration(providerValues: existingProtocol?.providerConfiguration)

            if manager.connection.status == .disconnecting {
                let deadline = ContinuousClock.now.advanced(by: .seconds(15))
                while manager.connection.status == .disconnecting {
                    try checkCancellation()
                    guard ContinuousClock.now < deadline else { throw TunnelError.connectionTimedOut }
                    try await Task.sleep(for: .milliseconds(150))
                }
            }

            let currentStatus = manager.connection.status
            if currentStatus == .connected || currentStatus == .connecting || currentStatus == .reasserting {
                guard existingConfig == configuration else {
                    throw TunnelError.configurationInUse
                }
                try await waitUntilConnected(manager)
                state = .connected
                return
            }
            guard currentStatus != .disconnecting else {
                throw TunnelError.operationInProgress
            }

            let tunnelProtocol = NETunnelProviderProtocol()
            tunnelProtocol.providerBundleIdentifier = providerBundleIdentifier
            tunnelProtocol.serverAddress = configuration.deviceAddress
            tunnelProtocol.providerConfiguration = configuration.providerValues
            tunnelProtocol.disconnectOnSleep = false

            manager.protocolConfiguration = tunnelProtocol
            manager.localizedDescription = displayName
            manager.isEnabled = true
            manager.isOnDemandEnabled = false

            try await manager.saveToPreferences()
            try checkCancellation()
            try await manager.loadFromPreferences()
            try checkCancellation()

            try manager.connection.startVPNTunnel()
            do {
                try await waitUntilConnected(manager)
                state = .connected
            } catch {
                manager.connection.stopVPNTunnel()
                throw error
            }
        } catch is CancellationError {
            state = .disconnected
            throw CancellationError()
        } catch {
            state = .failed(error.localizedDescription)
            throw error
        }
    }

    public func disconnect() {
        cancelled = true
        guard let manager else {
            state = .disconnected
            return
        }
        if manager.connection.status == .connected || manager.connection.status == .connecting || manager.connection.status == .reasserting {
            state = .disconnecting
        } else {
            state = .disconnected
        }
        manager.connection.stopVPNTunnel()
    }

    public func refreshStatus() async {
        if manager == nil {
            if let managers = try? await NETunnelProviderManager.loadAllFromPreferences() {
                let matching = managers.filter {
                    ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier
                        == providerBundleIdentifier
                }
                if matching.count == 1, let found = matching.first {
                    attachManager(found)
                }
            }
        }
        guard let manager else {
            state = .disconnected
            return
        }
        state = Self.mapStatus(manager.connection.status)
    }

    private func attachManager(_ manager: NETunnelProviderManager) {
        if self.manager === manager, statusObserver != nil {
            return
        }
        self.manager = manager
        let connection = manager.connection
        let token = NotificationCenter.default.addObserver(
            forName: .NEVPNStatusDidChange,
            object: connection,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, let current = self.manager else { return }
                self.state = Self.mapStatus(current.connection.status)
            }
        }
        statusObserver = NotificationObserverToken(token)
    }

    private func waitUntilConnected(_ manager: NETunnelProviderManager) async throws {
        let clock = ContinuousClock()
        let deadline = clock.now.advanced(by: .seconds(15))
        var sawTransition = false

        while clock.now < deadline {
            try checkCancellation()
            switch manager.connection.status {
            case .connected:
                return
            case .connecting, .reasserting:
                sawTransition = true
                state = .connecting
            case .invalid, .disconnecting:
                throw TunnelError.connectionStopped
            case .disconnected:
                if sawTransition {
                    throw TunnelError.connectionStopped
                }
            @unknown default:
                throw TunnelError.connectionStopped
            }
            try await Task.sleep(for: .milliseconds(150))
        }
        throw TunnelError.connectionTimedOut
    }

    private static func mapStatus(_ status: NEVPNStatus) -> TunnelState {
        switch status {
        case .connected: return .connected
        case .connecting, .reasserting: return .connecting
        case .disconnecting: return .disconnecting
        case .disconnected, .invalid: return .disconnected
        @unknown default: return .disconnected
        }
    }
    #else
    public func connect(configuration: TunnelConfiguration = .standard) async throws {
        guard !busy else { throw TunnelError.operationInProgress }
        guard !providerBundleIdentifier.isEmpty else {
            state = .failed(TunnelError.invalidConfiguration.localizedDescription)
            throw TunnelError.invalidConfiguration
        }

        busy = true
        cancelled = false
        defer { busy = false }

        if state == .connected {
            guard simulatedConfiguration == configuration else {
                throw TunnelError.configurationInUse
            }
            return
        }

        state = .connecting
        try checkCancellation()
        simulatedConfiguration = configuration
        state = .connected
    }

    public func disconnect() {
        cancelled = true
        if state == .connected || state == .connecting {
            state = .disconnecting
        }
        simulatedConfiguration = nil
        state = .disconnected
    }

    public func refreshStatus() async {}
    #endif

    private func checkCancellation() throws {
        try Task.checkCancellation()
        if cancelled {
            throw CancellationError()
        }
    }
}

#if os(iOS) && !targetEnvironment(macCatalyst)
private final class NotificationObserverToken: @unchecked Sendable {
    private let token: NSObjectProtocol
    init(_ token: NSObjectProtocol) { self.token = token }
    deinit { NotificationCenter.default.removeObserver(token) }
}
#endif
#endif
