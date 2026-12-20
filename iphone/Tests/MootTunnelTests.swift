import Foundation
import XCTest
@testable import MootTunnel

final class MootTunnelTests: XCTestCase {
    func testStandardConfigurationDefaults() {
        let config = TunnelConfiguration.standard
        XCTAssertEqual(config.interfaceAddress, "10.7.1.1")
        XCTAssertEqual(config.deviceAddress, "10.7.0.1")
        XCTAssertEqual(config.remotePairingPort, 49152)
    }

    func testValidPrivateRangesAccepted() throws {
        let validPairs: [(String, String, UInt16)] = [
            ("10.0.0.1", "10.255.255.254", 49152),
            ("172.16.0.1", "172.31.255.254", 62078),
            ("192.168.1.10", "192.168.1.11", 8080),
            ("100.64.0.1", "100.127.255.254", 49152),
            ("169.254.1.1", "169.254.1.2", 49152),
        ]
        for (iface, device, port) in validPairs {
            let config = try TunnelConfiguration(
                interfaceAddress: iface,
                deviceAddress: device,
                remotePairingPort: port
            )
            XCTAssertEqual(config.interfaceAddress, iface)
            XCTAssertEqual(config.deviceAddress, device)
            XCTAssertEqual(config.remotePairingPort, port)
        }
    }

    func testInvalidAddressesAndPortRejected() {
        let invalidPairs: [(String, String)] = [
            ("10.7.1.1", "10.7.1.1"),
            ("0.0.0.0", "10.7.0.1"),
            ("127.0.0.1", "10.7.0.1"),
            ("8.8.8.8", "10.7.0.1"),
            ("10.7.1.1/32", "10.7.0.1"),
            ("10.07.1.1", "10.7.0.1"),
            ("fe80::1", "10.7.0.1"),
            ("10.7.1.256", "10.7.0.1"),
            ("", "10.7.0.1"),
        ]
        for (iface, device) in invalidPairs {
            XCTAssertThrowsError(try TunnelConfiguration(interfaceAddress: iface, deviceAddress: device)) { error in
                XCTAssertEqual(error as? TunnelError, .invalidAddresses)
            }
        }
        XCTAssertThrowsError(try TunnelConfiguration(interfaceAddress: "10.7.1.1", deviceAddress: "10.7.0.1", remotePairingPort: 0)) { error in
            XCTAssertEqual(error as? TunnelError, .invalidPort)
        }
    }

    func testProviderValuesRoundTrip() throws {
        let original = try TunnelConfiguration(interfaceAddress: "10.8.1.1", deviceAddress: "10.8.0.1", remotePairingPort: 51234)
        XCTAssertEqual(TunnelConfiguration(providerValues: original.providerValues), original)
        XCTAssertNil(TunnelConfiguration(providerValues: nil))
        XCTAssertNil(TunnelConfiguration(providerValues: ["mootTunnelVersion": "2", "interfaceAddress": "10.7.1.1", "deviceAddress": "10.7.0.1"]))
    }

    func testReflectValidTCPAndUDPPacketsPreservesChecksums() throws {
        let route = LocalPacketRoute(configuration: .standard)
        let tcp = buildIPv4Packet(proto: 6, src: [10, 7, 1, 1], dst: [10, 7, 0, 1], payload: Data("hello-moot-tcp".utf8))
        XCTAssertEqual(onesComplementChecksum(tcp.prefix(20)), 0)
        let reflectedTCP = try XCTUnwrap(route.reflect(tcp))
        XCTAssertEqual([UInt8](reflectedTCP[12..<16]), [10, 7, 0, 1])
        XCTAssertEqual([UInt8](reflectedTCP[16..<20]), [10, 7, 1, 1])
        XCTAssertEqual(onesComplementChecksum(reflectedTCP.prefix(20)), 0)
        XCTAssertNil(route.reflect(reflectedTCP)) // loop prevention

        let udp = buildIPv4Packet(proto: 17, src: [10, 7, 1, 1], dst: [10, 7, 0, 1], payload: Data("moot-udp".utf8))
        let reflectedUDP = try XCTUnwrap(route.reflect(udp))
        XCTAssertEqual([UInt8](reflectedUDP[12..<16]), [10, 7, 0, 1])
        XCTAssertEqual([UInt8](reflectedUDP[16..<20]), [10, 7, 1, 1])
        XCTAssertEqual(onesComplementChecksum(reflectedUDP.prefix(20)), 0)
    }

    func testDropsMalformedAndNonMatchingPackets() {
        let route = LocalPacketRoute(configuration: .standard)
        XCTAssertNil(route.reflect(Data()))
        XCTAssertNil(route.reflect(Data(repeating: 0x45, count: 19)))

        var ipv6 = [UInt8](repeating: 0, count: 40)
        ipv6[0] = 0x60
        XCTAssertNil(route.reflect(Data(ipv6)))

        let icmp = buildIPv4Packet(proto: 1, src: [10, 7, 1, 1], dst: [10, 7, 0, 1], payload: Data([1, 2, 3, 4]))
        XCTAssertNil(route.reflect(icmp))

        let wrongDst = buildIPv4Packet(proto: 6, src: [10, 7, 1, 1], dst: [10, 7, 0, 2], payload: Data([1, 2]))
        XCTAssertNil(route.reflect(wrongDst))
    }

    func testVPNRouteCheckDoesNotCrash() {
        let status = VPNRouteCheck.status(for: .standard)
        switch status {
        case .active(let iface, _): XCTAssertTrue(iface.hasPrefix("utun"))
        case .inactive(let reason), .misconfigured(let reason): XCTAssertFalse(reason.isEmpty)
        }
    }

    private func buildIPv4Packet(proto: UInt8, src: [UInt8], dst: [UInt8], payload: Data) -> Data {
        let total = 20 + payload.count
        var header = [UInt8](repeating: 0, count: 20)
        header[0] = 0x45
        header[2] = UInt8((total >> 8) & 0xFF)
        header[3] = UInt8(total & 0xFF)
        header[8] = 64
        header[9] = proto
        for i in 0..<4 { header[12 + i] = src[i]; header[16 + i] = dst[i] }
        let sum = onesComplementChecksum(Data(header))
        header[10] = UInt8((sum >> 8) & 0xFF)
        header[11] = UInt8(sum & 0xFF)
        return Data(header) + payload
    }

    private func onesComplementChecksum(_ data: Data) -> UInt16 {
        var sum: UInt32 = 0
        var idx = data.startIndex
        while idx < data.endIndex {
            let hi = UInt32(data[idx]) << 8
            let next = data.index(after: idx)
            let lo = next < data.endIndex ? UInt32(data[next]) : 0
            sum += hi | lo
            idx = next < data.endIndex ? data.index(after: next) : data.endIndex
        }
        while (sum >> 16) != 0 { sum = (sum & 0xFFFF) + (sum >> 16) }
        return ~UInt16(sum & 0xFFFF)
    }
}
