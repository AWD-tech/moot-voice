import CryptoKit
import Foundation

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

    init(_ side: Side) { self.side = side }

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
            func derive(_ purpose: String) -> SymmetricKey {
                secret.hkdfDerivedSymmetricKey(using: SHA256.self, salt: transcript,
                    sharedInfo: Data("moot-pair-v1/\(purpose)".utf8), outputByteCount: 32)
            }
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
