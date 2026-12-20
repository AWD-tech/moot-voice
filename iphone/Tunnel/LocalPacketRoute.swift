import Foundation

/// Reflects IPv4 TCP/UDP packets sent from `interfaceAddress` to `deviceAddress`.
///
/// Swapping source and destination IPv4 addresses verbatim preserves 1's-complement checksums in
/// both the IPv4 header and TCP/UDP pseudoheaders.
public struct LocalPacketRoute: Equatable, Sendable {
    public let configuration: TunnelConfiguration

    private let interfaceIPv4: [UInt8]
    private let deviceIPv4: [UInt8]

    public init(configuration: TunnelConfiguration = .standard) {
        self.configuration = configuration
        self.interfaceIPv4 = TunnelConfiguration.parseIPv4Octets(configuration.interfaceAddress)!
        self.deviceIPv4 = TunnelConfiguration.parseIPv4Octets(configuration.deviceAddress)!
    }

    public func reflect(_ packet: Data) -> Data? {
        guard packet.count >= 20 else { return nil }

        var bytes = [UInt8](packet)

        guard (bytes[0] >> 4) == 4 else { return nil }

        let headerLength = Int(bytes[0] & 0x0F) * 4
        guard headerLength >= 20, headerLength <= bytes.count else { return nil }

        let totalLength = (Int(bytes[2]) << 8) | Int(bytes[3])
        guard totalLength >= headerLength, totalLength == bytes.count else { return nil }

        let protocolNumber = bytes[9]
        guard protocolNumber == 6 || protocolNumber == 17 else { return nil }

        guard bytes[12] == interfaceIPv4[0],
              bytes[13] == interfaceIPv4[1],
              bytes[14] == interfaceIPv4[2],
              bytes[15] == interfaceIPv4[3],
              bytes[16] == deviceIPv4[0],
              bytes[17] == deviceIPv4[1],
              bytes[18] == deviceIPv4[2],
              bytes[19] == deviceIPv4[3]
        else {
            return nil
        }

        bytes[12] = deviceIPv4[0]
        bytes[13] = deviceIPv4[1]
        bytes[14] = deviceIPv4[2]
        bytes[15] = deviceIPv4[3]
        bytes[16] = interfaceIPv4[0]
        bytes[17] = interfaceIPv4[1]
        bytes[18] = interfaceIPv4[2]
        bytes[19] = interfaceIPv4[3]

        return Data(bytes)
    }
}
