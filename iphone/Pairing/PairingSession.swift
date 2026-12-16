import CryptoKit
import Foundation
import Network

/// One connection, one key exchange. Throwing invalidates the connection.
struct PairingSession {
    enum Side: String {
        case phone, mac
        var other: Side { self == .phone ? .mac : .phone }
    }

    enum Message: Codable, Equatable {
        case approve
        case frontmost
        case append(String)
        case application(String)
        case saved(String)
        case unavailable

        fileprivate func allowed(from side: Side) -> Bool {
            switch self {
            case .approve: return false  // Only the explicit approval path can send this.
            case .frontmost: return side == .phone
            case .append(let text): return side == .phone && Scratchpad.valid(text)
            case .application(let name): return side == .mac && Scratchpad.valid(name)
            case .saved(let text): return side == .mac && Scratchpad.valid(text)
            case .unavailable: return side == .mac
            }
        }
    }

    enum Event: Equatable {
        case reveal(Data)
        case compare(String)
        case peerApproved
        case received(Message)
    }
    enum Failure: Error { case invalid }

    private let side: Side
    private let key = Curve25519.KeyAgreement.PrivateKey()
    private var peerCommitment: Data?
    private var outbound: SymmetricKey?
    private var inbound: SymmetricKey?
    private var sent: UInt64 = 0
    private var received: UInt64 = 0
    private(set) var approved = false
    private(set) var peerApproved = false
    var paired: Bool { approved && peerApproved }

    private let savedKey: Data?
    private var derivedKey: Data?
    var reconnectKey: Data? { paired ? savedKey ?? derivedKey : nil }
    init(_ side: Side, savedKey: Data? = nil) {
        self.side = side
        self.savedKey = savedKey
    }

    // Both sides commit before either public key is revealed. This prevents
    // choosing a new public key after observing the other peer's key.
    private func commit(_ publicKey: Data, from side: Side) -> Data {
        Data(SHA256.hash(data: Data("moot-pair-v1/\(side.rawValue)/".utf8) + publicKey))
    }

    var hello: Data { commit(key.publicKey.rawRepresentation, from: side) }

    mutating func accept(_ packet: Data) throws -> Event {
        guard !packet.isEmpty, packet.count <= PairFrame.limit else { throw Failure.invalid }
        if peerCommitment == nil {
            guard packet.count == 32 else { throw Failure.invalid }
            peerCommitment = packet
            return .reveal(key.publicKey.rawRepresentation)
        }
        guard let inbound else {
            guard packet.count == 32, commit(packet, from: side.other) == peerCommitment else {
                throw Failure.invalid
            }
            let peer = try Curve25519.KeyAgreement.PublicKey(rawRepresentation: packet)
            let secret = try key.sharedSecretFromKeyAgreement(with: peer)
            let own = key.publicKey.rawRepresentation
            guard packet != own, secret.withUnsafeBytes({ !$0.allSatisfy { $0 == 0 } }) else {
                throw Failure.invalid
            }
            let transcript = side == .phone ? own + packet : packet + own
            // A saved pairing authenticates the new ephemeral exchange. A
            // different peer cannot open the encrypted approval in either direction.
            var salt = transcript
            if let savedKey {
                guard savedKey.count == 32 else { throw Failure.invalid }
                salt = Data(HMAC<SHA256>.authenticationCode(for: Data("moot-resume-v1".utf8) + transcript,
                                                          using: SymmetricKey(data: savedKey)))
            }
            func derive(_ purpose: String) -> SymmetricKey {
                secret.hkdfDerivedSymmetricKey(using: SHA256.self, salt: salt,
                    sharedInfo: Data("moot-pair-v1/\(purpose)".utf8), outputByteCount: 32)
            }
            derivedKey = derive("resume").withUnsafeBytes { Data($0) }
            self.inbound = derive(side.other.rawValue)
            outbound = derive(side.rawValue)
            let number = derive("compare").withUnsafeBytes {
                $0.prefix(4).reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
            }
            let digits = String(format: "%08u", number % 100_000_000)
            return .compare(String(digits.prefix(4)) + " " + String(digits.suffix(4)))
        }
        // Bind each packet to its exact position. Reordering or replay fails.
        guard received < UInt64.max else { throw Failure.invalid }
        let box = try ChaChaPoly.SealedBox(combined: packet)
        let data = try ChaChaPoly.open(box, using: inbound, authenticating: Self.position(received))
        let message = try JSONDecoder().decode(Message.self, from: data)
        received += 1
        if !peerApproved {
            guard message == .approve else { throw Failure.invalid }
            peerApproved = true
            return .peerApproved
        }
        guard paired, message.allowed(from: side.other) else { throw Failure.invalid }
        return .received(message)
    }

    mutating func approve() throws -> Data {
        guard !approved else { throw Failure.invalid }
        let packet = try seal(.approve)
        approved = true
        return packet
    }

    mutating func send(_ message: Message) throws -> Data {
        guard paired, message.allowed(from: side) else { throw Failure.invalid }
        return try seal(message)
    }

    private static func position(_ n: UInt64) -> Data {
        withUnsafeBytes(of: n.bigEndian) { Data($0) }
    }

    private mutating func seal(_ message: Message) throws -> Data {
        guard let outbound, sent < UInt64.max else { throw Failure.invalid }
        let data = try JSONEncoder().encode(message)
        let packet = try ChaChaPoly.seal(data, using: outbound, authenticating: Self.position(sent)).combined
        sent += 1
        return packet
    }
}

enum PairFrame {
    static let limit = 4096

    static func wrap(_ packet: Data) throws -> Data {
        guard (1...limit).contains(packet.count) else { throw PairingSession.Failure.invalid }
        let count = UInt16(packet.count).bigEndian
        return withUnsafeBytes(of: count) { Data($0) } + packet
    }

    static func length(_ header: Data) -> Int? {
        guard header.count == 2 else { return nil }
        let size = header.reduce(0) { ($0 << 8) | Int($1) }
        return (1...limit).contains(size) ? size : nil
    }
}

/// Only plain, single-line text. Storage is limited to this device session.
struct Scratchpad {
    private(set) var notes: [String] = []
    static let capacity = 12

    static func valid(_ text: String) -> Bool {
        !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
        text.count <= 240 && text.utf8.count <= 960 &&
        !text.unicodeScalars.contains { scalar in
            CharacterSet.controlCharacters.contains(scalar) ||
            CharacterSet.newlines.contains(scalar) || scalar.properties.isBidiControl
        }
    }

    mutating func respond(to request: PairingSession.Message,
                          frontmost: () -> String?) throws -> PairingSession.Message {
        switch request {
        case .frontmost:
            guard let app = frontmost(), Self.valid(app) else { return .unavailable }
            return .application(app)
        case .append(let text):
            guard Self.valid(text), notes.count < Self.capacity else { return .unavailable }
            notes.append(text)
            guard let last = notes.last, last == text else { return .unavailable }
            return .saved(last)
        default: throw PairingSession.Failure.invalid
        }
    }
}


/// Restrict the optional direct transport to literal IPv4 endpoints.
/// Shared address space is a routing constraint. Authentication still comes
/// from PairingSession and the user's comparison on both devices.
struct TailnetAddress: Equatable {
    let ip: IPv4Address
    var text: String { ip.rawValue.map(String.init).joined(separator: ".") }

    init?(_ text: String) {
        guard text.utf8.count <= 15 else { return nil }
        let parts = text.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return nil }
        let octets = parts.compactMap { UInt8($0) }
        guard octets.count == 4, octets.map(String.init).joined(separator: ".") == text,
              let ip = IPv4Address(Data(octets)), Self.contains(ip) else { return nil }
        self.ip = ip
    }

    static func contains(_ ip: IPv4Address) -> Bool {
        let bytes = ip.rawValue
        return bytes.count == 4 && bytes[0] == 100 && (64...127).contains(bytes[1])
    }

    static func port(_ input: String) -> NWEndpoint.Port? {
        guard input.utf8.count <= 5, let value = UInt16(input), value > 0,
              String(value) == input else { return nil }
        return NWEndpoint.Port(rawValue: value)
    }

    func endpoint(_ port: NWEndpoint.Port) -> NWEndpoint {
        .hostPort(host: .ipv4(ip), port: port)
    }

    static func peerAllowed(_ endpoint: NWEndpoint?) -> Bool {
        guard case .hostPort(.ipv4(let peer), let port) = endpoint else { return false }
        return port != .any && contains(peer)
    }

    func matches(mac: NWEndpoint?, phone: NWEndpoint?, port: NWEndpoint.Port) -> Bool {
        guard case .hostPort(.ipv4(let host), let actual) = mac else { return false }
        return port != .any && actual == port && host.rawValue == ip.rawValue && Self.peerAllowed(phone)
    }

    static func listenerParameters(bind: TailnetAddress?) -> NWParameters {
        let params = parameters(tailscale: bind != nil)
        if let bind { params.requiredLocalEndpoint = bind.endpoint(.any) }
        else { params.acceptLocalOnly = true }
        return params
    }

    static func parameters(tailscale: Bool) -> NWParameters {
        let params = NWParameters.tcp
        params.includePeerToPeer = false
        params.preferNoProxies = true
        if tailscale {
            let options = params.defaultProtocolStack.internetProtocol as? NWProtocolIP.Options
            options?.version = .v4
        } else {
            params.prohibitedInterfaceTypes = [.cellular]
        }
        return params
    }
}
