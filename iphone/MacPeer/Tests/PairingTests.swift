import Foundation
import Network

/// Exercises the same protocol and note storage as both apps. This executable
/// doesn't link the view or transport, open sockets, or inspect running apps.
@main
struct PairingTests {
    typealias Session = PairingSession
    enum TestError: Error { case failed(String) }

    static func check(_ condition: @autoclosure () throws -> Bool, _ reason: String) throws {
        guard try condition() else { throw TestError.failed(reason) }
    }

    static func reject(_ operation: () throws -> Void, _ reason: String) throws {
        do { try operation() } catch { return }
        throw TestError.failed(reason)
    }

    struct Peers {
        var phone = Session(.phone)
        var mac = Session(.mac)

        mutating func compare() throws {
            let phoneCommit = phone.hello
            let macCommit = mac.hello
            guard case let .reveal(phoneKey) = try phone.accept(macCommit),
                  case let .reveal(macKey) = try mac.accept(phoneCommit),
                  case let .compare(a) = try phone.accept(macKey),
                  case let .compare(b) = try mac.accept(phoneKey),
                  a == b, a.count == 9, a.filter(\.isNumber).count == 8 else {
                throw TestError.failed("Comparison codes must agree")
            }
        }

        mutating func pair(macFirst: Bool = false) throws {
            try compare()
            if macFirst {
                _ = try phone.accept(mac.approve())
            } else {
                _ = try mac.accept(phone.approve())
            }
            try check(!phone.paired && !mac.paired, "One approval cannot pair either peer")
            try reject({ _ = try phone.send(.frontmost) }, "One-sided query")
            try reject({ _ = try mac.send(.application("Mail")) }, "One-sided app disclosure")
            if macFirst {
                _ = try mac.accept(phone.approve())
            } else {
                _ = try phone.accept(mac.approve())
            }
            try check(phone.paired && mac.paired, "Both approvals are necessary")
        }
    }

    static func testResume() throws {
        var first = Peers()
        try check(first.phone.reconnectKey == nil, "No key before confirmation")
        try first.pair()
        guard let key = first.phone.reconnectKey, key.count == 32, first.mac.reconnectKey == key
          else { throw TestError.failed("Shared trust after confirmation") }
        var next = Peers(phone: Session(.phone, savedKey: key), mac: Session(.mac, savedKey: key))
        try next.pair()
        try check(next.mac.reconnectKey == key, "Reconnect keeps trust")
        let old = try first.phone.send(.frontmost)
        try reject({ _ = try next.mac.accept(old) }, "Stale session replay")
        var wrong = Session(.phone, savedKey: Data(repeating: 0, count: 32))
        var mac = Session(.mac, savedKey: key)
        guard case .reveal(let pk) = try wrong.accept(mac.hello),
              case .reveal(let mk) = try mac.accept(wrong.hello) else { throw TestError.failed("Exchange") }
        _ = try wrong.accept(mk)
        _ = try mac.accept(pk)
        let packet = try wrong.approve()
        try reject({ _ = try mac.accept(packet) }, "Reject a different device")
        try check(!mac.paired, "Changed identity stayed unpaired")
    }

    static func testPairing() throws {
        var before = Peers()
        try reject({ _ = try before.phone.approve() }, "Premature approval")
        try reject({ _ = try before.mac.accept(Data(repeating: 0, count: 31)) }, "Bad commitment size")
        var attack = Peers()
        _ = try attack.phone.accept(attack.mac.hello)
        try reject({ _ = try attack.phone.accept(Data(repeating: 1, count: 32)) }, "Substituted key")
        var reflection = Peers()
        let hello = reflection.phone.hello
        guard case .reveal(let reflected) = try reflection.phone.accept(hello) else {
            throw TestError.failed("Missing reveal")
        }
        try reject({ _ = try reflection.phone.accept(reflected) }, "Reflected key")
        // A valid encrypted request must still fail on a Mac that has
        // received the phone's approval but has never approved locally.
        var split = Peers()
        try split.compare()
        _ = try split.mac.accept(split.phone.approve())
        var unapprovedMac = split.mac
        _ = try split.phone.accept(split.mac.approve())
        let prematureQuery = try split.phone.send(.frontmost)
        try reject({ _ = try unapprovedMac.accept(prematureQuery) }, "Missing local confirmation")
        var a = Peers()
        var b = Peers()
        try check(a.phone.hello != b.phone.hello, "Fresh session material")
        try a.pair()
        try b.pair(macFirst: true)
        try reject({ _ = try a.phone.approve() }, "Duplicate approval")
        try reject({ _ = try a.phone.send(.approve) }, "Forged confirmation")
        try reject({ _ = try a.phone.send(.saved("X")) }, "Wrong-direction receipt")
        try reject({ _ = try a.mac.send(.frontmost) }, "Wrong-direction command")
        let query = try a.phone.send(.frontmost)
        try reject({ _ = try b.mac.accept(query) }, "Cross-session packet")
        try check(try a.mac.accept(query) == .received(.frontmost), "App query")
        try reject({ _ = try a.mac.accept(query) }, "Replay")
    }

    static func testEncryptionAndOrdering() throws {
        var a = Peers()
        try a.pair()
        let text = "Reading list 9146: Loons on Lake Erie."
        let first = try a.phone.send(.append(text))
        let second = try a.phone.send(.frontmost)
        try check(first.range(of: Data(text.utf8)) == nil, "Plaintext note leaked")
        var changed = first
        changed[changed.count - 1] ^= 1
        var receiver = a.mac
        try reject({ _ = try receiver.accept(changed) }, "Tampered ciphertext")
        try reject({ _ = try a.mac.accept(second) }, "Out-of-order packet")
        var truncated = Peers()
        try truncated.pair()
        try reject({ _ = try truncated.mac.accept(Data([1, 2, 3])) }, "Truncated encrypted packet")
        var other = Peers()
        try other.compare()
        let approval = try other.phone.approve()
        try reject({ _ = try other.phone.accept(approval) }, "Reflected approval")
    }

    static func testRequests() throws {
        var a = Peers()
        try a.pair()
        var pad = Scratchpad()
        func roundTrip(_ request: Session.Message) throws -> Session.Message {
            guard case let .received(command) = try a.mac.accept(a.phone.send(request)) else {
                throw TestError.failed("Missing request")
            }
            let response = try pad.respond(to: command) { "Notes" }
            guard case let .received(reply) = try a.phone.accept(a.mac.send(response)) else {
                throw TestError.failed("Missing reply")
            }
            return reply
        }
        try check(try roundTrip(.frontmost) == .application("Notes"), "Application name")
        try check(try pad.respond(to: .frontmost, frontmost: { nil }) == .unavailable, "Unknown app")
        let note = "A note with text only, including / and $."
        try check(try roundTrip(.append(note)) == .saved(note), "Readback")
        try check(pad.notes == [note], "Stored note")
        for text in ["", "  ", "a\nb", "\u{202E}ab", String(repeating: "a", count: 241)] {
            try reject({ _ = try a.phone.send(.append(text)) }, "Invalid note")
        }
        for _ in 1..<Scratchpad.capacity {
            try check(try roundTrip(.append("test")) == .saved("test"), "Note below capacity")
        }
        try check(try roundTrip(.append("extra")) == .unavailable, "Capacity")
        try check(pad.notes.count == Scratchpad.capacity && pad.notes.first == note, "No overwrite")
    }

    static func testFrames() throws {
        for length in [1, 32, 255, 256, PairFrame.limit] {
            let payload = Data(repeating: 42, count: length)
            let frame = try PairFrame.wrap(payload)
            try check(PairFrame.length(frame.prefix(2)) == length && frame.dropFirst(2) == payload, "Length prefix")
        }
        try reject({ _ = try PairFrame.wrap(Data()) }, "Empty frame")
        try reject({ _ = try PairFrame.wrap(Data(count: PairFrame.limit + 1)) }, "Oversize frame")
        for invalid in [Data(), Data([1]), Data([0, 0]), Data([255, 255])] {
            try check(PairFrame.length(invalid) == nil, "Invalid header")
        }
    }

    static func testTailscalePolicy() throws {
        for text in ["100.64.0.0", "100.100.2.8", "100.127.255.255"] {
            try check(TailnetAddress(text)?.text == text, "Canonical address")
        }
        for text in ["", "0.0.0.0", "127.0.0.1", "100.63.255.255", "100.128.0.0",
                     "100.64.0.256", "100.064.0.1", "100.64.0.+1", "100.64.0", "100.64.0.1:123",
                     " 100.64.0.1", "100.64.0.1\n", "::ffff:100.64.0.1", "100.64.0.1%utun0",
                     "192.168.1.1", "mac.local", "https://100.64.0.1"] {
            try check(TailnetAddress(text) == nil, "Unsupported address accepted")
        }
        for text in ["1", "55000", "65535"] {
            try check(TailnetAddress.port(text)?.rawValue == UInt16(text), "Valid port")
        }
        for text in ["", "0", "65536", "-1", "+1", " 42", "042", "80\n", "http"] {
            try check(TailnetAddress.port(text) == nil, "Invalid port accepted")
        }
        guard let address = TailnetAddress("100.104.3.1"), let phone = TailnetAddress("100.74.2.9")
        else { throw TestError.failed("Literal addresses") }
        let destination = address.endpoint(52000)
        let source = phone.endpoint(55000)
        try check(address.matches(mac: destination, phone: source, port: 52000), "Matching endpoints")
        try check(!address.matches(mac: source, phone: destination, port: 52000), "Different Mac")
        try check(!address.matches(mac: destination, phone: source, port: 52001), "Different port")
        try check(!address.matches(mac: nil, phone: source, port: 52000), "Missing Mac address")
        for peer: NWEndpoint? in [nil, .hostPort(host: "192.168.1.2", port: 91),
                                  .hostPort(host: .name("100.64.0.1", nil), port: 91),
                                  .hostPort(host: .ipv6(.loopback), port: 91), phone.endpoint(.any)] {
            try check(!address.matches(mac: destination, phone: peer, port: 52000), "Invalid peer")
        }
        // Configuration only. Never create a listener, connection or browser.
        let local = TailnetAddress.listenerParameters(bind: nil)
        try check(local.acceptLocalOnly && local.prohibitedInterfaceTypes?.contains(.cellular) == true, "Local default")
        let listener = TailnetAddress.listenerParameters(bind: address)
        try check(listener.requiredLocalEndpoint == address.endpoint(.any), "Scoped, system-assigned port")
        try check(!listener.acceptLocalOnly && !listener.includePeerToPeer, "Explicit tunnel mode")
        let client = TailnetAddress.parameters(tailscale: true)
        try check(client.prohibitedInterfaceTypes?.contains(.cellular) != true && !client.includePeerToPeer,
                  "Cellular only for the selected transport")
        try check(TailnetAddress.parameters(tailscale: false).prohibitedInterfaceTypes?.contains(.cellular) == true,
                  "Never carry Tailscale settings into local mode")
    }

    static func main() throws {
        try testPairing()
        try testResume()
        try testEncryptionAndOrdering()
        try testRequests()
        try testFrames()
        try testTailscalePolicy()
        print("Passed 6 offline suites covering pairing, encryption, requests, framing and Tailscale policy.")
    }
}
