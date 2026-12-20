#if canImport(NetworkExtension)
import Darwin
import Foundation
@preconcurrency import NetworkExtension

/// Base Packet Tunnel Provider for Moot. Subclass this inside the Packet Tunnel Extension target
/// and declare the subclass as `NSExtensionPrincipalClass`.
open class MootPacketTunnelProvider: NEPacketTunnelProvider, @unchecked Sendable {
    private let queue = DispatchQueue(label: "org.mootvoice.tunnel.packet-route", qos: .userInitiated)
    private var generation: UUID?
    private var route: LocalPacketRoute?

    open override func startTunnel(
        options: [String: NSObject]?,
        completionHandler: @escaping (Error?) -> Void
    ) {
        let completion = StartCompletion(completionHandler)
        queue.async {
            guard let tunnelProtocol = self.protocolConfiguration as? NETunnelProviderProtocol,
                  let config = TunnelConfiguration(providerValues: tunnelProtocol.providerConfiguration)
            else {
                self.generation = nil
                self.route = nil
                completion.invoke(TunnelError.invalidConfiguration)
                return
            }

            let sessionID = UUID()
            self.generation = sessionID
            self.route = LocalPacketRoute(configuration: config)

            let settings = NEPacketTunnelNetworkSettings(tunnelRemoteAddress: config.deviceAddress)
            let ipv4Settings = NEIPv4Settings(
                addresses: [config.interfaceAddress],
                subnetMasks: ["255.255.255.255"]
            )
            ipv4Settings.includedRoutes = [
                NEIPv4Route(destinationAddress: config.deviceAddress, subnetMask: "255.255.255.255")
            ]
            ipv4Settings.excludedRoutes = [.default()]
            settings.ipv4Settings = ipv4Settings
            settings.mtu = 1500

            self.setTunnelNetworkSettings(settings) { error in
                self.queue.async {
                    guard self.generation == sessionID else {
                        completion.invoke(TunnelError.connectionStopped)
                        return
                    }
                    if let error {
                        self.generation = nil
                        self.route = nil
                        completion.invoke(error)
                        return
                    }
                    self.readPacketsLoop(generation: sessionID)
                    completion.invoke(nil)
                }
            }
        }
    }

    open override func stopTunnel(
        with reason: NEProviderStopReason,
        completionHandler: @escaping () -> Void
    ) {
        let completion = StopCompletion(completionHandler)
        queue.async {
            self.generation = nil
            self.route = nil
            completion.invoke()
        }
    }

    private func readPacketsLoop(generation sessionID: UUID) {
        guard generation == sessionID else { return }
        packetFlow.readPackets { [weak self] packets, protocols in
            guard let self else { return }
            self.queue.async {
                guard self.generation == sessionID, let route = self.route else { return }

                var reflected: [Data] = []
                reflected.reserveCapacity(packets.count)

                for (packet, family) in zip(packets, protocols) where family.int32Value == AF_INET {
                    if let output = route.reflect(packet) {
                        reflected.append(output)
                    }
                }

                if !reflected.isEmpty {
                    let families = Array(repeating: NSNumber(value: AF_INET), count: reflected.count)
                    guard self.packetFlow.writePackets(reflected, withProtocols: families) else {
                        self.generation = nil
                        self.route = nil
                        self.cancelTunnelWithError(TunnelError.packetWriteFailed)
                        return
                    }
                }

                self.readPacketsLoop(generation: sessionID)
            }
        }
    }
}

private final class StartCompletion: @unchecked Sendable {
    let invoke: (Error?) -> Void
    init(_ invoke: @escaping (Error?) -> Void) { self.invoke = invoke }
}

private final class StopCompletion: @unchecked Sendable {
    let invoke: () -> Void
    init(_ invoke: @escaping () -> Void) { self.invoke = invoke }
}
#endif
