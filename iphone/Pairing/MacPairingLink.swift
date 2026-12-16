import Combine
import Foundation
import Network
#if os(macOS)
import AppKit
#endif

/// All Network callbacks and all UI transitions run on the main queue.
/// No browser, listener, session key or timer is created at launch.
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

    private var listener: NWListener?
    private var browser: NWBrowser?
    private var connection: NWConnection?
    private var timeout: DispatchWorkItem?
    private var replyTimeout: DispatchWorkItem?
    private var session: PairingSession?
    private var pending: PairingSession.Message?

    private func parameters() -> NWParameters {
        let params = NWParameters.tcp
        params.prohibitedInterfaceTypes = [.cellular]
        params.includePeerToPeer = false
        params.preferNoProxies = true
        return params
    }

    func start() {
        guard phase == .idle else { return }
        phase = .looking
        expire(after: 120)
        #if os(macOS)
        do {
            let params = parameters()
            params.acceptLocalOnly = true
            let listener = try NWListener(using: params)
            let name = "Moot Mac " + String(UUID().uuidString.prefix(6))
            self.listener = listener
            listener.service = NWListener.Service(name: name, type: Self.serviceType, domain: "local.")
            listener.newConnectionLimit = 1
            listener.newConnectionHandler = { [weak self, weak listener] peer in
                MainActor.assumeIsolated {
                    guard let self, let listener, self.listener === listener, self.phase == .looking else {
                        peer.cancel()
                        return
                    }
                    self.connect(peer, as: .mac)
                }
            }
            listener.stateUpdateHandler = { [weak self, weak listener] state in
                MainActor.assumeIsolated {
                    guard let self, let listener, self.listener === listener else { return }
                    switch state {
                    case .ready: self.status = "On your iPhone, choose \(name)."
                    case .waiting: self.status = "Waiting for local network access."
                    case .failed: self.stop("Couldn’t advertise this Mac. Check local network access.")
                    default: break
                    }
                }
            }
            status = "Starting local pairing…"
            listener.start(queue: .main)
        } catch { stop("Couldn’t start local pairing.") }
        #else
        status = "Looking for a Mac on this Wi-Fi network…"
        let browser = NWBrowser(for: .bonjour(type: Self.serviceType, domain: "local."), using: parameters())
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
        connect(NWConnection(to: mac.endpoint, using: parameters()), as: .phone)
    }
    #endif

    private func connect(_ peer: NWConnection, as side: PairingSession.Side) {
        endDiscovery()
        phase = .connecting
        status = "Connecting…"
        connection = peer
        expire(after: 20)
        peer.stateUpdateHandler = { [weak self, weak peer] state in
            MainActor.assumeIsolated {
                guard let self, let peer, self.connection === peer else { return }
                switch state {
                case .ready:
                    guard self.session == nil else { return }
                    let session = PairingSession(side)
                    self.session = session
                    self.transmit(session.hello)
                    self.receive(peer)
                case .failed, .cancelled: self.stop("Connection closed.")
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
        status = "Connected for up to ten minutes."
        expire(after: 600)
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
        let work = DispatchWorkItem { [weak self] in self?.stop("Session expired. Pair again to reconnect.") }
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
        phase = .idle
        status = message
    }
}
