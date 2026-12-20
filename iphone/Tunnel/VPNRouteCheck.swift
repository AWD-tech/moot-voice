import Darwin
import Foundation

/// Status of the OS route to `TunnelConfiguration.deviceAddress:remotePairingPort`.
public enum VPNRouteStatus: Equatable, Sendable {
    case active(interface: String, localAddress: String)
    case inactive(reason: String)
    case misconfigured(reason: String)

    public var isActive: Bool {
        if case .active = self { return true }
        return false
    }
}

/// Verifies via unconnected UDP `socket` + `Darwin.connect` + `getsockname` + `getifaddrs`
/// that traffic to `deviceAddress:remotePairingPort` traverses a `utun*` interface from `interfaceAddress`.
public enum VPNRouteCheck {
    public static func status(for config: TunnelConfiguration = .standard) -> VPNRouteStatus {
        let fd = socket(AF_INET, SOCK_DGRAM, 0)
        guard fd >= 0 else {
            return .inactive(reason: "Unable to create UDP probe socket (errno \(errno)).")
        }
        defer { close(fd) }

        var destination = sockaddr_in()
        destination.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        destination.sin_family = sa_family_t(AF_INET)
        destination.sin_port = config.remotePairingPort.bigEndian

        guard config.deviceAddress.withCString({ inet_pton(AF_INET, $0, &destination.sin_addr) }) == 1 else {
            return .misconfigured(reason: "Invalid device IPv4 address: \(config.deviceAddress).")
        }

        var expectedSource = in_addr()
        guard config.interfaceAddress.withCString({ inet_pton(AF_INET, $0, &expectedSource) }) == 1 else {
            return .misconfigured(reason: "Invalid interface IPv4 address: \(config.interfaceAddress).")
        }

        let connectResult = withUnsafePointer(to: &destination) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockaddrPointer in
                Darwin.connect(fd, sockaddrPointer, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        guard connectResult == 0 else {
            return .inactive(
                reason: "No route to \(config.deviceAddress):\(config.remotePairingPort) (errno \(errno))."
            )
        }

        var source = sockaddr_in()
        var sourceLength = socklen_t(MemoryLayout<sockaddr_in>.size)
        let socknameResult = withUnsafeMutablePointer(to: &source) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockaddrPointer in
                getsockname(fd, sockaddrPointer, &sourceLength)
            }
        }
        guard socknameResult == 0 else {
            return .inactive(reason: "Unable to determine local source address (errno \(errno)).")
        }

        let sourceAddress = formatIPv4(source.sin_addr)

        var interfaces: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&interfaces) == 0 else {
            return .inactive(reason: "Unable to enumerate network interfaces (errno \(errno)).")
        }
        defer { freeifaddrs(interfaces) }

        var matchedTunnelInterface: String?
        var matchedOtherInterface: String?
        var cursor = interfaces

        while let entry = cursor {
            defer { cursor = entry.pointee.ifa_next }
            guard let addr = entry.pointee.ifa_addr,
                  Int32(addr.pointee.sa_family) == AF_INET
            else {
                continue
            }

            let ifName = String(cString: entry.pointee.ifa_name)
            let ip = UnsafeRawPointer(addr)
                .assumingMemoryBound(to: sockaddr_in.self)
                .pointee
                .sin_addr
                .s_addr

            if ip == destination.sin_addr.s_addr {
                return .misconfigured(
                    reason: "Device address \(config.deviceAddress) is bound locally on interface \(ifName)."
                )
            }

            if ip == source.sin_addr.s_addr {
                if ifName.hasPrefix("utun") {
                    matchedTunnelInterface = ifName
                } else if matchedOtherInterface == nil {
                    matchedOtherInterface = ifName
                }
            }
        }

        if let tunnelInterface = matchedTunnelInterface {
            if source.sin_addr.s_addr == expectedSource.s_addr {
                return .active(interface: tunnelInterface, localAddress: sourceAddress)
            }
            return .misconfigured(
                reason: "Route to \(config.deviceAddress) uses \(tunnelInterface) with source \(sourceAddress), expected \(config.interfaceAddress)."
            )
        }

        if let otherInterface = matchedOtherInterface {
            return .inactive(
                reason: "Route to \(config.deviceAddress) traverses \(otherInterface) (\(sourceAddress)) rather than a utun interface."
            )
        }

        return .inactive(
            reason: "Selected source address \(sourceAddress) does not match any active IPv4 interface."
        )
    }

    private static func formatIPv4(_ address: in_addr) -> String {
        var addr = address
        var buffer = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
        guard inet_ntop(AF_INET, &addr, &buffer, socklen_t(INET_ADDRSTRLEN)) != nil else {
            return "unknown"
        }
        return String(cString: buffer)
    }
}
