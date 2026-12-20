import Foundation

/// Errors thrown when validating or managing the Moot local packet tunnel.
public enum TunnelError: Error, Equatable, Sendable, LocalizedError {
    case invalidAddresses
    case invalidPort
    case invalidConfiguration
    case operationInProgress
    case configurationInUse
    case connectionTimedOut
    case connectionStopped
    case packetWriteFailed

    public var errorDescription: String? {
        switch self {
        case .invalidAddresses:
            return "Tunnel interface and device addresses must be two distinct private IPv4 addresses without subnet suffixes."
        case .invalidPort:
            return "Remote pairing port must be between 1 and 65535."
        case .invalidConfiguration:
            return "The Moot tunnel configuration is missing or incompatible."
        case .operationInProgress:
            return "A tunnel connection operation is already in progress."
        case .configurationInUse:
            return "Disconnect the active tunnel before changing its configuration."
        case .connectionTimedOut:
            return "The Moot tunnel did not reach the connected state in time."
        case .connectionStopped:
            return "The Moot tunnel stopped before completing startup."
        case .packetWriteFailed:
            return "Failed to write reflected packets back to the tunnel flow."
        }
    }
}

/// Configuration for the on-device `/32` IPv4 reflection tunnel used by Moot.
///
/// Passed from the host app to the Packet Tunnel Extension through
/// `NETunnelProviderProtocol.providerConfiguration`, requiring no App Group.
public struct TunnelConfiguration: Equatable, Sendable, Codable {
    public static let defaultInterfaceAddress = "10.7.1.1"
    public static let defaultDeviceAddress = "10.7.0.1"
    public static let defaultRemotePairingPort: UInt16 = 49152

    private static let schemaVersionKey = "mootTunnelVersion"
    private static let schemaVersionValue = "1"
    private static let interfaceAddressKey = "interfaceAddress"
    private static let deviceAddressKey = "deviceAddress"
    private static let remotePairingPortKey = "remotePairingPort"

    public let interfaceAddress: String
    public let deviceAddress: String
    public let remotePairingPort: UInt16

    public static let standard = try! TunnelConfiguration(
        interfaceAddress: defaultInterfaceAddress,
        deviceAddress: defaultDeviceAddress,
        remotePairingPort: defaultRemotePairingPort
    )

    public init(
        interfaceAddress: String = TunnelConfiguration.defaultInterfaceAddress,
        deviceAddress: String = TunnelConfiguration.defaultDeviceAddress,
        remotePairingPort: UInt16 = TunnelConfiguration.defaultRemotePairingPort
    ) throws {
        guard let interfaceOctets = Self.parseIPv4Octets(interfaceAddress),
              let deviceOctets = Self.parseIPv4Octets(deviceAddress),
              Self.isAllowedPrivateIPv4(interfaceOctets),
              Self.isAllowedPrivateIPv4(deviceOctets),
              interfaceOctets != deviceOctets
        else {
            throw TunnelError.invalidAddresses
        }
        guard remotePairingPort != 0 else {
            throw TunnelError.invalidPort
        }
        self.interfaceAddress = interfaceAddress
        self.deviceAddress = deviceAddress
        self.remotePairingPort = remotePairingPort
    }

    private enum CodingKeys: String, CodingKey {
        case interfaceAddress
        case deviceAddress
        case remotePairingPort
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let interfaceAddress = try container.decode(String.self, forKey: .interfaceAddress)
        let deviceAddress = try container.decode(String.self, forKey: .deviceAddress)
        let remotePairingPort = try container.decodeIfPresent(UInt16.self, forKey: .remotePairingPort)
            ?? Self.defaultRemotePairingPort
        try self.init(
            interfaceAddress: interfaceAddress,
            deviceAddress: deviceAddress,
            remotePairingPort: remotePairingPort
        )
    }

    public var providerValues: [String: Any] {
        [
            Self.schemaVersionKey: Self.schemaVersionValue,
            Self.interfaceAddressKey: interfaceAddress,
            Self.deviceAddressKey: deviceAddress,
            Self.remotePairingPortKey: Int(remotePairingPort),
        ]
    }

    public init?(providerValues: [String: Any]?) {
        guard let values = providerValues,
              values[Self.schemaVersionKey] as? String == Self.schemaVersionValue,
              let interfaceAddress = values[Self.interfaceAddressKey] as? String,
              let deviceAddress = values[Self.deviceAddressKey] as? String
        else {
            return nil
        }

        let port: UInt16
        if let rawPort = values[Self.remotePairingPortKey] {
            guard let parsedPort = Self.parsePort(rawPort) else {
                return nil
            }
            port = parsedPort
        } else {
            port = Self.defaultRemotePairingPort
        }

        do {
            try self.init(
                interfaceAddress: interfaceAddress,
                deviceAddress: deviceAddress,
                remotePairingPort: port
            )
        } catch {
            return nil
        }
    }

    public static func parseIPv4Octets(_ address: String) -> [UInt8]? {
        let parts = address.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        var octets: [UInt8] = []
        octets.reserveCapacity(4)
        for part in parts {
            guard !part.isEmpty, part.allSatisfy({ $0.isASCII && $0.isNumber }) else {
                return nil
            }
            guard let value = UInt8(part), String(value) == part else {
                return nil
            }
            octets.append(value)
        }
        return octets
    }

    public static func isAllowedPrivateIPv4(_ address: String) -> Bool {
        guard let octets = parseIPv4Octets(address) else { return false }
        return isAllowedPrivateIPv4(octets)
    }

    static func isAllowedPrivateIPv4(_ octets: [UInt8]) -> Bool {
        guard octets.count == 4 else { return false }
        let a = octets[0]
        let b = octets[1]
        if a == 10 { return true }
        if a == 172 && (16...31).contains(b) { return true }
        if a == 192 && b == 168 { return true }
        if a == 100 && (64...127).contains(b) { return true }
        if a == 169 && b == 254 { return true }
        return false
    }

    private static func parsePort(_ rawValue: Any) -> UInt16? {
        if let port = rawValue as? UInt16 {
            return port == 0 ? nil : port
        }
        if let intValue = rawValue as? Int {
            guard intValue > 0, intValue <= Int(UInt16.max) else { return nil }
            return UInt16(intValue)
        }
        if let number = rawValue as? NSNumber {
            if CFGetTypeID(number) == CFBooleanGetTypeID() {
                return nil
            }
            let intValue = number.intValue
            guard number.doubleValue == Double(intValue),
                  intValue > 0,
                  intValue <= Int(UInt16.max)
            else {
                return nil
            }
            return UInt16(intValue)
        }
        return nil
    }
}
