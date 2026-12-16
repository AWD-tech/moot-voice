import SwiftUI

@main
struct MootMacPeer: App {
    var body: some Scene {
        Window("Moot Mac Peer", id: "pair") {
            MacPairingView()
                .frame(minWidth: 390, minHeight: 440)
        }
        .defaultSize(width: 470, height: 540)
    }
}
