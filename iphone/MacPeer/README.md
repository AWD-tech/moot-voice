# Moot Mac Peer

Moot Mac Peer is a standalone Mac companion for the iPhone app. You can ask for the name of the app in front or add a short note to the companion’s temporary scratchpad. The Mac app uses no Accessibility, Apple Events, screen recording, microphone or clipboard access.

## Build and test

Use a Mac with macOS 14 or later and Xcode with the iOS 18 SDK or newer. From the repository root, run the following commands.

```sh
bash iphone/MacPeer/build.sh
xcrun --sdk iphoneos swiftc -swift-version 5 -target arm64-apple-ios18.0 -typecheck iphone/Pairing/*.swift
```

The build script runs six offline suites, compiles a sandboxed app for the current Mac, signs it locally and verifies the signature. Find the result at `iphone/MacPeer/.build/Moot Mac Peer.app`. This development build has no distribution signature or notarization. A rebuild may trigger a fresh local network permission prompt.

The offline executable exercises the real pairing protocol, message encryption, note storage and frame limits. It also checks Tailscale addresses, ports and transport policies. It substitutes a fixed app name for the Mac lookup. It never starts a GUI or a listener. Discovery, permission prompts and phone-to-Mac communication need a separate device trial.

## Connect on the local network

This is the default. Discovery and local connections exclude cellular.

1. Put both devices on the same trusted local network. Open **Moot Mac Peer** and click **Start pairing**.
2. In the iPhone app, open the Mac companion and tap **Find a Mac**. Allow local network access on both devices if prompted.
3. Pick the name shown on your Mac. Compare all eight digits on the two screens. If anything differs or someone else started pairing, cancel on both devices.
4. Tap **The codes match** on each device. Both confirmations are required for each new session.
5. Bring an app such as Notes to the front on the Mac. Ask **Which app is in front?** from the phone. Only the app name is requested. The Mac window shows when the name was shared.
6. Type a short line on the phone and tap **Add note on Mac**. The phone verifies the Mac’s stored text against what you sent. Check the note appears once in the Mac window.
7. Disconnect on either device. Confirm the notes disappear and a new connection requires approval again.

The scratchpad holds 12 single-line notes of up to 240 characters each. Notes live in this window for the session. Save anything important elsewhere before disconnecting. The phone does not retry an unanswered request.

## Remember a Tailscale pairing

For a development install, pass `--pair-from-mac PHONE_IP MAC_IP PORT` to both apps. Open the phone app first. Use the two devices’ Tailscale IPv4 addresses and an unused high TCP port. The Mac initiates the connection to the phone. Compare and confirm the codes on both screens once. Both apps store a separate reconnect key after confirmation. The iPhone uses its device-only Keychain. The Mac uses a private file inside the companion sandbox. Each reconnection negotiates fresh traffic keys and verifies the saved secret. Commands and notes are never replayed.

Open both apps to reconnect after a restart. iOS may suspend connections while the phone is locked or another app is active. Use **Disconnect and forget** on both devices before replacing the pairing or changing addresses. The companion can exchange a frontmost app name and temporary notes. Phone controls run separately on the iPhone.

## Optional Tailscale connection

This option connects **Moot Mac Peer** to the iPhone **Mac** tab. It has the same two capabilities as local pairing. You can check the frontmost Mac app name and add a temporary note. It does not expose Moot Trial, change the phone’s loopback-only App Control service, start a test runner, route voice commands or provide remote desktop control.

1. Use two trusted devices already connected to the same tailnet. Keep both screens available. Moot does not install, configure or sign in to Tailscale. Your existing network policy must allow the connection.
2. On the Mac, choose **Tailscale**, enter this Mac’s Tailscale IPv4 address and click **Start Tailscale pairing**. Use the address assigned to an active point-to-point interface. Moot requests a listener bound to that single address with an operating-system-assigned port. The window shows the address and port together.
3. On the phone, choose **Mac → Tailscale**. Copy the address and port into their separate fields and tap **Connect over Tailscale**. Cellular data may be used. There is no Bonjour discovery or automatic fallback to the local network in this mode.
4. Compare all eight digits in person on both screens. If they match and you initiated pairing, choose **The codes match** on both devices. Disconnect when finished. For a new session, use the newly displayed port.

Only literal IPv4 addresses from `100.64.0.0` through `100.127.255.255` and decimal ports from 1 through 65535 are accepted. DNS names, URLs and IPv6 addresses are rejected. Both endpoints must be in that range and the Mac address and port must match the selected destination before key exchange. If the path changes to an invalid endpoint, the session closes. Shared address space alone cannot prove Tailscale membership or identity. Verify the codes even when both devices show a Tailscale connection.

The offline checks inspect network parameters and synthetic endpoints. They do not start a listener or prove connectivity over Wi-Fi or cellular. A live two-device trial is still required.

## Integration

Include all `iphone/Pairing/*.swift` files in the Swift 5 iOS 18 target. Present `MacPairingView()` in a navigation stack. Both bundles need the following keys. The Mac plist already has them.

```xml
<key>NSBonjourServices</key>
<array><string>_mootpair._tcp</string></array>
<key>NSLocalNetworkUsageDescription</key>
<string>Find your Mac on this network when you choose to pair.</string>
```

The Mac target also includes `MootMacPeer.swift`, `Info.plist` and the sandbox entitlements. Keep `MacPeer/Tests` out of application targets. The only network entitlement in the Mac app is [incoming connections](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.network.server).

## Session limits and review

- Pairing starts after a button press. In local mode, the Mac advertises a randomly named Bonjour service and accepts one [local-link connection](https://developer.apple.com/documentation/network/nwparameters/acceptlocalonly). Listening and browsing end when a peer connects. No external server or stored pairing credential is used.
- Discovery or waiting for a direct connection expires after two minutes. Connection setup has 20 seconds and the code check has 90 seconds. There is no expiry timer after approval. Closing the connection clears the scratchpad. A saved pairing can reconnect after sleep or a return to the app. Unanswered requests end the session after 15 seconds.
- The TCP handshake exchanges SHA-256 commitments followed by ephemeral Curve25519 public keys. Both sides derive independent send, receive and comparison keys with HKDF-SHA256. Approvals, requests and responses are encrypted with ChaChaPoly. Each direction authenticates a packet counter. Invalid frames, tampering, replay and unexpected messages close the connection.
- The comparison code is the identity check. A service name or IP address alone cannot authenticate a Mac. Discovery names and public handshake data are visible on the network. Compare the codes on devices you can see. The pairing design uses [CryptoKit](https://developer.apple.com/documentation/cryptokit) and has not had an independent security audit.
- A paired phone can request the frontmost app name throughout the session. Pair only with a trusted phone. Messages have a fixed set of operations. Note text is displayed verbatim and cannot run commands or change another app.
