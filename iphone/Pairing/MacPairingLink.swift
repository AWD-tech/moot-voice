import Combine
import Security
import Darwin
import Foundation
import Network
#if os(macOS)
import AppKit
#endif

/// All Network callbacks and all UI transitions run on the main queue.
/// Only previously approved peers reconnect automatically.
@MainActor
final class MacPairingLink: ObservableObject {
    static let serviceType = "_mootpair._tcp"
    enum Phase: Equatable {
        case idle
        case looking
        case connecting
        case compare(String)
        case paired
    }
    struct NearbyMac: Identifiable {
        let name: String
        let endpoint: NWEndpoint
        var id: NWEndpoint { endpoint }
    }

    @Published private(set) var phase: Phase = .idle
    @Published private(set) var nearby: [NearbyMac] = []
    @Published private(set) var status = ""
    @Published private(set) var approved = false
    @Published private(set) var busy = false
    @Published private(set) var savedNotes = 0
    @Published private(set) var pad = Scratchpad()
    @Published private(set) var tailnetDestination: String?

    @Published private(set) var remembered = TrustedPair.load() != nil
    private var route: (phone: String, mac: String, port: UInt16)?
    private var trusted: TrustedPair?
    private var retry: Task<Void, Never>?
    private var paused = false
    private var retryDelay = 1

    func resume() {
        paused = false
        guard phase == .idle, let saved = TrustedPair.load(),
              let phone = TailnetAddress(saved.phone), let mac = TailnetAddress(saved.mac),
              let port = NWEndpoint.Port(rawValue: saved.port) else { return }
        remembered = true
        connectFromMac(phone: phone, mac: mac, port: port)
    }
    func background() {
        // Changing apps is the normal path for App Control. Keep the
        // authenticated pipe (or trusted listener) until the OS suspends it.
        // An unfinished first pairing always needs both screens visible.
        if !remembered || trusted == nil { pause() }
    }
    func pause() {
        paused = true
        retry?.cancel()
        stop("Waiting for both devices.")
    }
    func forget() {
        retry?.cancel()
        trusted = nil
        remembered = !TrustedPair.remove()
        stop(remembered ? "Unlock and try forgetting this pairing again." : "Disconnected and pairing forgotten.")
    }
    private func reconnect() {
        guard remembered, !paused, trusted != nil else { return }
        retry?.cancel()
        let delay = retryDelay
        retryDelay = min(5, delay * 2)
        status = "Waiting for the paired device. Retrying automatically."
        retry = Task { [weak self] in
            do { try await Task.sleep(for: .seconds(delay)) } catch { return }
            guard let self, !self.paused, self.remembered, !Task.isCancelled else { return }
            self.resume()
        }
    }
    private var listener: NWListener?
    private var browser: NWBrowser?
    private var connection: NWConnection?
    private var timeout: DispatchWorkItem?
    private var replyTimeout: DispatchWorkItem?
    private var session: PairingSession?
    private var pending: PairingSession.Message?

    // Inspect local addresses only on an explicit Tailscale start. A carrier
    // address on an ordinary LAN interface must not enable this listener.
    private static func tunnelAddresses() -> [TailnetAddress] {
        var first: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&first) == 0, let first else { return [] }
        var addresses: [TailnetAddress] = []
        defer { freeifaddrs(first) }
        var cursor: UnsafeMutablePointer<ifaddrs>? = first
        let required = UInt32(IFF_UP | IFF_POINTOPOINT)
        while let entry = cursor?.pointee {
            cursor = entry.ifa_next
            guard entry.ifa_flags & required == required,
                  let socket = entry.ifa_addr, socket.pointee.sa_family == AF_INET else { continue }
            #if os(iOS)
            // Exclude the cellular interface even if it has a carrier-grade NAT address.
            guard String(cString: entry.ifa_name).hasPrefix("utun") else { continue }
            #endif
            let bytes = socket.withMemoryRebound(to: sockaddr_in.self, capacity: 1) {
                withUnsafeBytes(of: $0.pointee.sin_addr) { Data($0) }
            }
            if let address = TailnetAddress(bytes.map(String.init).joined(separator: ".")) {
                addresses.append(address)
            }
        }
        return addresses
    }

    func start(tailscale: Bool = false, address: String = "", port: String = "") {
        guard phase == .idle, !remembered else { return }
        route = nil
        #if os(macOS)
        var target: TailnetAddress?
        #endif
        if tailscale {
            guard let ip = TailnetAddress(address) else {
                status = "Enter a Tailscale IPv4 address in 100.64.0.0 through 100.127.255.255."
                return
            }
            #if os(macOS)
            guard Self.tunnelAddresses().contains(ip) else {
                status = "This address isn’t on an active tunnel on this Mac. Check Tailscale."
                return
            }
            target = ip
            #else
            guard let number = TailnetAddress.port(port) else {
                status = "Enter the port shown by Moot Mac Peer."
                return
            }
            let parameters = TailnetAddress.parameters(tailscale: true)
            // Prefer an unambiguous tunnel source over a competing cellular route.
            // iOS may hide interfaces. Always validate both endpoints before sending.
            let sources = Self.tunnelAddresses()
            if sources.contains(ip) {
                status = "That’s this iPhone’s address. Enter the Mac’s Tailscale address."
                return
            }
            if sources.count == 1, let source = sources.first {
                parameters.requiredLocalEndpoint = source.endpoint(.any)
            }
            tailnetDestination = ip.text + ":" + String(number.rawValue)
            let connection = NWConnection(to: ip.endpoint(number), using: parameters)
            connect(connection, as: .phone, target: ip, port: number)
            return
            #endif
        }
        phase = .looking
        expire(after: 120)
        #if os(macOS)
        do {
            let params = TailnetAddress.listenerParameters(bind: target)
            let listener = try NWListener(using: params)
            let name = "Moot Mac " + String(UUID().uuidString.prefix(6))
            self.listener = listener
            if target == nil {
                listener.service = NWListener.Service(name: name, type: Self.serviceType, domain: "local.")
                listener.newConnectionLimit = 1
            }
            listener.newConnectionHandler = { [weak self, weak listener] peer in
                MainActor.assumeIsolated {
                    guard let self, let listener, self.listener === listener, self.phase == .looking else {
                        peer.cancel()
                        return
                    }
                    if let target {
                        guard TailnetAddress.peerAllowed(peer.endpoint),
                              let port = listener.port, port != .any else { peer.cancel(); return }
                        self.connect(peer, as: .mac, target: target, port: port)
                    } else {
                        self.connect(peer, as: .mac)
                    }
                }
            }
            listener.stateUpdateHandler = { [weak self, weak listener] state in
                MainActor.assumeIsolated {
                    guard let self, let listener, self.listener === listener else { return }
                    switch state {
                    case .ready:
                        if let target {
                            guard let port = listener.port, port != .any else { self.invalid(); return }
                            self.tailnetDestination = target.text + ":" + String(port.rawValue)
                            self.status = "Enter this Mac address and port on your iPhone."
                        } else {
                            self.status = "On your iPhone, choose \(name)."
                        }
                    case .waiting(let error):
                        self.status = tailscale ? "Waiting for the selected tunnel. \(error.localizedDescription)" : "Waiting for local network access."
                    case .failed(let error):
                        self.stop(tailscale ? "Couldn’t listen on that Tailscale address. \(error.localizedDescription)"
                                           : "Couldn’t advertise this Mac. Check local network access.")
                    default: break
                    }
                }
            }
            status = tailscale ? "Starting Tailscale pairing…" : "Starting local pairing…"
            listener.start(queue: .main)
        } catch { stop("Couldn’t start pairing on the selected network.") }
        #else
        status = "Looking for a Mac on this Wi-Fi network…"
        let browser = NWBrowser(for: .bonjour(type: Self.serviceType, domain: "local."), using: TailnetAddress.parameters(tailscale: false))
        self.browser = browser
        browser.stateUpdateHandler = { [weak self, weak browser] state in
            MainActor.assumeIsolated {
                guard let self, let browser, self.browser === browser else { return }
                switch state {
                case .waiting: self.status = "Waiting for local network access."
                case .ready: self.status = "Choose the name shown on your Mac."
                case .failed: self.stop("Couldn’t find Macs. Check local network access.")
                default: break
                }
            }
        }
        browser.browseResultsChangedHandler = { [weak self, weak browser] results, _ in
            MainActor.assumeIsolated {
                guard let self, let browser, self.browser === browser else { return }
                self.nearby = results.compactMap { entry -> NearbyMac? in
                    guard case let .service(name, _, _, _) = entry.endpoint,
                          name.range(of: #"^Moot Mac [0-9A-F]{6}$"#, options: .regularExpression) != nil else {
                        return nil
                    }
                    return NearbyMac(name: name, endpoint: entry.endpoint)
                }.sorted { $0.name < $1.name }
            }
        }
        browser.start(queue: .main)
        #endif
    }

    #if os(iOS)
    func choose(_ mac: NearbyMac) {
        guard phase == .looking, nearby.contains(where: { $0.id == mac.id }) else { return }
        connect(NWConnection(to: mac.endpoint, using: TailnetAddress.parameters(tailscale: false)), as: .phone)
    }
    #endif

    // A phone can also listen for the Mac. Keep the same roles and key exchange.
    func connectFromMac(phone: TailnetAddress, mac: TailnetAddress, port: NWEndpoint.Port) {
        guard phase == .idle, phone.text != mac.text, port != .any else { return }
        retry?.cancel()
        trusted = TrustedPair.load()
        if let saved = trusted, saved.phone != phone.text || saved.mac != mac.text || saved.port != port.rawValue {
            status = "Forget the existing pairing before changing devices."
            return
        }
        guard !remembered || trusted != nil else { status = "Unlock to reconnect."; return }
        route = (phone.text, mac.text, port.rawValue)
        tailnetDestination = phone.text + ":" + String(port.rawValue)
        #if os(macOS)
        guard Self.tunnelAddresses().contains(mac) else { stop("Check the Mac’s Tailscale address."); return }
        let params = TailnetAddress.parameters(tailscale: true)
        params.requiredLocalEndpoint = mac.endpoint(.any)
        connect(NWConnection(to: phone.endpoint(port), using: params), as: .mac,
                target: phone, port: port, initiatingMac: mac)
        #else
        do {
            let params = TailnetAddress.parameters(tailscale: true)
            params.allowLocalEndpointReuse = true
            params.requiredLocalEndpoint = phone.endpoint(port)
            let server = try NWListener(using: params)
            listener = server
            phase = .looking
            if trusted == nil { expire(after: 120) }
            status = "Waiting for the Mac over Tailscale…"
            server.newConnectionHandler = { [weak self, weak server] peer in
                MainActor.assumeIsolated {
                    guard let self, let server, self.listener === server, self.phase == .looking,
                          case .hostPort(.ipv4(let ip), _) = peer.endpoint, ip.rawValue == mac.ip.rawValue
                    else { peer.cancel(); return }
                    self.connect(peer, as: .phone, target: phone, port: port, initiatingMac: mac)
                }
            }
            server.stateUpdateHandler = { [weak self, weak server] state in
                MainActor.assumeIsolated {
                    guard let self, let server, self.listener === server else { return }
                    if case .failed(let error) = state { self.stop(error.localizedDescription) }
                }
            }
            server.start(queue: .main)
        } catch { stop("Couldn’t listen on the iPhone’s Tailscale address.") }
        #endif
    }

    private func connect(_ peer: NWConnection, as side: PairingSession.Side,
                         target: TailnetAddress? = nil, port: NWEndpoint.Port = .any, initiatingMac: TailnetAddress? = nil) {
        endDiscovery()
        phase = .connecting
        status = "Connecting…"
        connection = peer
        expire(after: 20)
        let validPath: (NWPath?) -> Bool = { path in
            guard let target else { return true }
            let local = path?.localEndpoint
            let remote = path?.remoteEndpoint
            if let initiatingMac {
                let mac = side == .mac ? local : remote
                let phone = side == .phone ? local : remote
                guard case .hostPort(.ipv4(let host), let sourcePort) = mac, sourcePort != .any,
                      case .hostPort(.ipv4(let ip), let destination) = phone else { return false }
                return host.rawValue == initiatingMac.ip.rawValue && ip.rawValue == target.ip.rawValue && destination == port
            }
            return target.matches(mac: side == .mac ? local : remote,
                                  phone: side == .phone ? local : remote, port: port)
        }
        if target != nil {
            peer.pathUpdateHandler = { [weak self, weak peer] path in
                MainActor.assumeIsolated {
                    guard let self, let peer, self.connection === peer, self.session != nil else { return }
                    if !validPath(path) { self.stop("The Tailscale path changed. Pair again.") }
                }
            }
        }
        peer.stateUpdateHandler = { [weak self, weak peer] state in
            MainActor.assumeIsolated {
                guard let self, let peer, self.connection === peer else { return }
                switch state {
                case .ready:
                    guard self.session == nil else { return }
                    guard validPath(peer.currentPath) else {
                        self.stop("Tailscale endpoints didn’t match. Check both devices.")
                        return
                    }
                    if target != nil { self.status = "Connected. Exchanging pairing keys…" }
                    let session = PairingSession(side, savedKey: self.trusted?.key)
                    self.session = session
                    self.transmit(session.hello)
                    self.receive(peer)
                case .waiting(let error) where target != nil && self.session == nil:
                    self.status = "Waiting for Tailscale. \(error.localizedDescription)"
                    // Restart only a waiting outbound connection, within the original
                    // deadline. Never retry a handshake or replay paired requests.
                    if (initiatingMac == nil && side == .phone) || (initiatingMac != nil && side == .mac) {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { [weak self, weak peer] in
                            guard let self, let peer, self.connection === peer, self.session == nil,
                                  case .waiting = peer.state else { return }
                            self.status = "Retrying over Tailscale…"
                            peer.restart()
                        }
                    }
                case .failed(let error):
                    self.stop("Connection failed. \(error.localizedDescription)")
                case .cancelled: self.stop("Connection closed.")
                default: break
                }
            }
        }
        peer.start(queue: .main)
    }

    private func receive(_ peer: NWConnection, bodyLength: Int? = nil) {
        let size = bodyLength ?? 2
        peer.receive(minimumIncompleteLength: size, maximumLength: size) { [weak self, weak peer] data, _, ended, error in
            MainActor.assumeIsolated {
                guard let self, let peer, self.connection === peer else { return }
                guard !ended, error == nil, let data, data.count == size else {
                    self.stop("Connection closed.")
                    return
                }
                if bodyLength == nil {
                    guard let length = PairFrame.length(data) else { self.invalid(); return }
                    self.receive(peer, bodyLength: length)
                    return
                }
                do {
                    try self.process(data)
                    if self.connection === peer { self.receive(peer) }
                } catch { self.invalid() }
            }
        }
    }

    private func transmit(_ data: Data) {
        guard let peer = connection, let frame = try? PairFrame.wrap(data) else { invalid(); return }
        peer.send(content: frame, completion: .contentProcessed { [weak self, weak peer] error in
            MainActor.assumeIsolated {
                guard error != nil, let self, let peer, self.connection === peer else { return }
                self.stop("Couldn’t send to the other device.")
            }
        })
    }

    private func process(_ packet: Data) throws {
        guard let event = try session?.accept(packet) else { throw PairingSession.Failure.invalid }
        switch event {
        case .reveal(let key):
            transmit(key)
        case .compare(let code):
            if trusted != nil {
                // Both sides must prove the saved key on this fresh connection.
                guard let proof = try session?.approve() else { throw PairingSession.Failure.invalid }
                approved = true
                status = "Verifying saved pairing…"
                transmit(proof)
                return
            }
            phase = .compare(code)
            status = "Check that both screens show exactly the same code."
            expire(after: 90)
        case .peerApproved:
            if !approved { status = "The other device confirmed. Check the code yourself." }
            finishIfReady()
        case .received(let message):
            guard phase == .paired else { throw PairingSession.Failure.invalid }
            #if os(macOS)
            let reply = try pad.respond(to: message) {
                NSWorkspace.shared.frontmostApplication?.localizedName
            }
            switch reply {
            case .application: status = "Shared the frontmost app name."
            case .saved: status = "Added a note from the iPhone."
            default: status = "Couldn’t complete this request."
            }
            guard let packet = try session?.send(reply) else { throw PairingSession.Failure.invalid }
            transmit(packet)
            #else
            guard let pending else { throw PairingSession.Failure.invalid }
            switch (pending, message) {
            case (.frontmost, .application(let name)): status = name + " is in front."
            case (.append(let sent), .saved(let stored)) where sent == stored:
                savedNotes += 1
                status = "Verified your note on the Mac."
            case (_, .unavailable): status = "The Mac couldn’t complete that request."
            default: throw PairingSession.Failure.invalid
            }
            replyTimeout?.cancel()
            replyTimeout = nil
            self.pending = nil
            busy = false
            #endif
        }
    }

    func confirm() {
        guard case .compare = phase, !approved else { return }
        guard let approval = try? session?.approve() else { invalid(); return }
        approved = true
        status = "Waiting for confirmation on the other device…"
        transmit(approval)
        finishIfReady()
    }

    private func finishIfReady() {
        guard session?.paired == true else { return }
        phase = .paired
        timeout?.cancel()
        timeout = nil
        retryDelay = 1
        if let route, trusted == nil, let key = session?.reconnectKey {
            let pair = TrustedPair(phone: route.phone, mac: route.mac, port: route.port, key: key)
            if pair.save() { trusted = pair; remembered = true }
        }
        status = remembered ? "Connected. Reconnects automatically." : "Connected until disconnected."
    }

    #if os(iOS)
    func request(_ message: PairingSession.Message) {
        guard phase == .paired, !busy else { return }
        guard let packet = try? session?.send(message) else { invalid(); return }
        pending = message
        busy = true
        status = "Waiting for your Mac…"
        let work = DispatchWorkItem { [weak self] in
            self?.stop("The Mac didn’t reply. The result is unknown.")
        }
        replyTimeout = work
        DispatchQueue.main.asyncAfter(wallDeadline: .now() + 15, execute: work)
        transmit(packet)
    }
    #endif

    private func expire(after seconds: TimeInterval) {
        timeout?.cancel()
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            switch self.phase {
            case .connecting where self.session != nil:
                self.stop("Connected, but the pairing key exchange timed out. Start pairing again on both devices.")
            case .connecting:
                if case .waiting(let error) = self.connection?.state {
                    self.stop("Couldn’t connect. \(error.localizedDescription)")
                } else if let destination = self.tailnetDestination {
                    self.stop("No TCP response from \(destination). Check the Mac’s current port and Tailscale access, then try again.")
                } else {
                    self.stop("Connection timed out. Start pairing again.")
                }
            case .looking:
                self.stop(self.tailnetDestination == nil
                    ? "Pairing timed out after two minutes. Start pairing again."
                    : "No device connected in two minutes. Start pairing again for a new port.")
            default:
                self.stop("Session expired. Pair again to reconnect.")
            }
        }
        timeout = work
        DispatchQueue.main.asyncAfter(wallDeadline: .now() + seconds, execute: work)
    }

    private func endDiscovery() {
        listener?.cancel()
        listener = nil
        browser?.cancel()
        browser = nil
        nearby = []
    }

    private func invalid() { stop("Couldn’t verify the connection. Pair again to reconnect.") }

    func stop(_ message: String = "Disconnected.") {
        timeout?.cancel()
        timeout = nil
        replyTimeout?.cancel()
        replyTimeout = nil
        endDiscovery()
        connection?.cancel()
        connection = nil
        session = nil
        pending = nil
        approved = false
        busy = false
        pad = Scratchpad()
        savedNotes = 0
        tailnetDestination = nil
        phase = .idle
        status = message
        reconnect()
    }
}

/// One explicitly confirmed pair. Persist no notes, commands or traffic keys.
private struct TrustedPair: Codable {
    let phone: String
    let mac: String
    let port: UInt16
    let key: Data

    #if os(iOS)
    private static let item: [String:Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "org.mootvoice.peer.v1",
        kSecAttrAccount as String: "companion",
        kSecAttrSynchronizable as String: false
    ]
    #else
    // The locally signed Mac companion uses its private sandbox, leaving
    // the user's login keychain untouched across local development builds.
    private static var file: URL { URL.applicationSupportDirectory.appendingPathComponent("MootPeer-v1") }
    #endif
    static func load() -> Self? {
        #if os(iOS)
        var query = item
        query[kSecReturnData as String] = true
        var data: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &data) == errSecSuccess,
              let bytes = data as? Data else { return nil }
        #else
        guard let bytes = try? Data(contentsOf: file) else { return nil }
        #endif
        guard let pair = try? JSONDecoder().decode(Self.self, from: bytes),
              pair.key.count == 32, pair.port != 0, pair.phone != pair.mac,
              TailnetAddress(pair.phone) != nil, TailnetAddress(pair.mac) != nil else { return nil }
        return pair
    }
    func save() -> Bool {
        guard let bytes = try? JSONEncoder().encode(self) else { return false }
        #if os(iOS)
        let attributes: [String:Any] = [
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecValueData as String: bytes
        ]
        let status = SecItemUpdate(Self.item as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            return SecItemAdd(Self.item.merging(attributes) { _, value in value } as CFDictionary, nil) == errSecSuccess
        }
        return status == errSecSuccess
        #else
        do {
            let parent = Self.file.deletingLastPathComponent()
            try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true,
                                                     attributes: [.posixPermissions: 0o700])
            var target = Self.file
            try bytes.write(to: target, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: target.path)
            var flags = URLResourceValues()
            flags.isExcludedFromBackup = true
            try target.setResourceValues(flags)
            return true
        } catch { _ = Self.remove(); return false }
        #endif
    }
    static func remove() -> Bool {
        #if os(iOS)
        let result = SecItemDelete(item as CFDictionary)
        return result == errSecSuccess || result == errSecItemNotFound
        #else
        guard FileManager.default.fileExists(atPath: file.path) else { return true }
        do { try FileManager.default.removeItem(at: file); return true } catch { return false }
        #endif
    }
}
