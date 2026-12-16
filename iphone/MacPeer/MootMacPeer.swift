import SwiftUI

@main
struct MootMacPeer: App {
    @StateObject private var link = MacPairingLink()
    var body: some Scene {
        Window("Moot Mac Peer", id: "pair") {
            MacPairingView(link: link)
                .frame(minWidth: 390, minHeight: 440)
        }
        .defaultSize(width: 470, height: 540)
    }
}
