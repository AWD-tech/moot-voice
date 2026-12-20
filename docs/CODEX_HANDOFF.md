# Codex Session Handoff — Standalone Moot for iOS (`codex/moot-iphone`)

**Date:** 2026-12-20  
**Repo:** `AWD-tech/moot-voice`  
**Branch:** `codex/moot-iphone`  
**Worktree:** `/Users/admin/.codex/worktrees/moot-iphone/moot-voice`  
**Audit log & research:** [`docs/iphone-findings.md`](iphone-findings.md)

---

## 1. Mission & Architecture (Read First)

Moot for iOS was rebuilt on `codex/moot-iphone` to be a **100% standalone on-device iPhone voice & vision automation agent** — replacing the unshippable Mac-tethered XCUITest runner (`Moot Trial` / `iCTRLUITests`) and the blind 500-char `openrouter/free` regex/integer router with three clean layers:

1. **Embedded Loopback Packet Tunnel (`MootTunnel`)**
   - Files: `iphone/Tunnel/` (`TunnelConfiguration.swift`, `LocalPacketRoute.swift`, `VPNRouteCheck.swift`, `MootPacketTunnelProvider.swift`, `MootTunnelController.swift`), `iphone/TunnelExtension/PacketTunnelProvider.swift`, `iphone/Config/MootTunnel.entitlements`, `iphone/Config/MootMobile.entitlements`.
   - App extension target `MootTunnel` (`org.mootvoice.mobile.tunnel`) embedded inside `MootMobile`.
   - Reflects `/32` IPv4 TCP/UDP (`10.7.1.1 ↔ 10.7.0.1`) locally with `excludedRoutes = [.default()]` (normal internet traffic untouched, no checksum recomputation needed).

2. **Standalone On-Device CoreDevice Transport (`MootCoreDevice` Rust staticlib → XCFramework)**
   - Files: `iphone/CoreDeviceRust/` (`Cargo.toml`, `src/transport/` MIT-licensed hardened RemotePairing/TLS-PSK/CDTunnel, `src/pairing.rs`, `src/session.rs`, `src/ffi.rs`, `src/lib.rs`, `include/MootCoreDevice.h`, `build.sh`).
   - Built into `.build/MootCoreDevice.xcframework` (`aarch64-apple-ios` + `aarch64-apple-ios-sim`) via `iphone/CoreDeviceRust/build.sh` and statically linked into `MootMobile`.
   - Uses iOS 27 on-device `_remotepairing-pairable-host._tcp` 6-digit PIN pairing, hardened Ed25519 pair-verify, CDTunnel, and persistent RSD `ScreenCaptureServiceClient`, `UniversalHidServiceClient`, `IndigoHidClient`, `AppServiceClient` (any bundle ID), and `PasteboardServiceClient`.
   - Runs all FFI work on a dedicated **4 MiB-stack OS thread** so iOS's 512 KiB GCD worker stacks never overflow.
   - **CRITICAL INVARIANT:** **NEVER enable `DisplayServiceClient` audio/video streaming** — on iOS it silences the microphone and camera system-wide. Keep screenshot-only capture + HID!

3. **General 6-Primitive Vision-Action Loop & Praefectus-Style Fencer (`MootAgent`)**
   - Files: `iphone/Agent/` (`PhoneDriver.swift`, `AgentAction.swift`, `OperationLedger.swift`, `ActionFencer.swift`, `VisionAutomationClient.swift`, `AgentLoop.swift`).
   - Exposes 6 general primitives (`openApp`, `tap`, `swipe`, `typeText`, `pressHome`, `wait`/`done`/`askUser`) to real vision models (`VisionProvider`: OpenRouter / OpenAI, default `openai/gpt-4.1-mini` / `google/gemini-2.5-flash` / `anthropic/claude-sonnet-4`) with ~804px JPEG frames and a pooled `URLSession`.
   - Durable append-only JSONL `OperationLedger` (`Application Support/MootAgent/ledger.jsonl`), 30s observation TTL, 15m session lease, strict pre-dispatch pixel+geometry re-check for `.external`/`.destructive` actions, mandatory `releaseAll()` + `.outcomeUnknown` (`retrySafe == false`) halt on mid-flight failures, and explicit confirmation sheets (`AgentApprovalSheet`) only for external/destructive actions (never globally blocking keyboards/sheets/menus).

4. **App Integration**
   - `iphone/App/CoreDeviceBridge.swift` (`CoreDevicePhoneDriver: PhoneDriver`, `CoreDevicePairingStore`, `PairingBonjourAdvertiser`)
   - `iphone/App/StandaloneAgentSession.swift` (tunnel + pairing + PIN local notification banner + CoreDevice connect + `AgentLoop` + background task lease)
   - `iphone/App/StandaloneControlView.swift` (`StandaloneControlSection`, `AgentApprovalSheet`)
   - Wired into `iphone/App/Assistant.swift`, `iphone/App/MootApp.swift` (includes `#if DEBUG` `--standalone-selftest` launch flag), `iphone/App/ControlView.swift`, `iphone/App/ProviderSettings.swift`, `iphone/App/AutomationProvider.swift`, `iphone/project.yml`, `iphone/Package.swift`, `iphone/Scripts/smoke`, `iphone/Scripts/check`.

---

## 2. Local Environment & Proven Commands

- **Mac toolchain:** Xcode `26.6` (`iOS 26.5` SDK), Rust `1.95.0` via `rustup` (`aarch64-apple-ios` & `aarch64-apple-ios-sim` installed), XcodeGen `2.46.0`.
- **Target hardware:** Physical **iPhone 13** (`iOS 27.2.1`, Developer Mode enabled), `devicectl` ID `40EE6E6F-2D65-53A2-BA70-6BAAA84159AA`, paired wirelessly over Wi-Fi.
- **Signing:** Paid Apple Developer Team `9W9W69669V` (`Apple Development: Ekpere Omenuko (KPMSTGGZ33)` in `~/Library/Keychains/login.keychain-db`). Apple already provisioned `org.mootvoice.mobile` and `org.mootvoice.mobile.tunnel` (with Packet Tunnel entitlement).

### Rebuild Rust XCFramework (only needed if `iphone/CoreDeviceRust/` changes)
```sh
cd /Users/admin/.codex/worktrees/moot-iphone/moot-voice
iphone/CoreDeviceRust/build.sh
cd iphone/CoreDeviceRust && cargo test
```
*(Note: `build.sh` explicitly resolves the `rustup` 1.95.0 toolchain so it doesn't hit Homebrew's host-only `rustc`.)*

### Run Full Local Verification
```sh
cd /Users/admin/.codex/worktrees/moot-iphone/moot-voice/iphone
xcodegen generate
Scripts/check --without-icon
```

### Signed Wireless Build + Install + Live Self-Test on iPhone 13
```sh
cd /Users/admin/.codex/worktrees/moot-iphone/moot-voice/iphone
xcodebuild -quiet -project Moot.xcodeproj -target MootMobile -sdk iphoneos -configuration Debug \
  -allowProvisioningUpdates \
  DEVELOPMENT_TEAM=9W9W69669V \
  CODE_SIGN_STYLE=Automatic \
  "OTHER_CODE_SIGN_FLAGS=--keychain /Users/admin/Library/Keychains/login.keychain-db" \
  EXCLUDED_SOURCE_FILE_NAMES=moot.icon ASSETCATALOG_COMPILER_APPICON_NAME= \
  SYMROOT="$PWD/../.build/SignedDevice" OBJROOT="$PWD/../.build/SignedObj" \
  ARCHS=arm64 -jobs 2 build

xcrun devicectl device install app --device 40EE6E6F-2D65-53A2-BA70-6BAAA84159AA \
  "$PWD/../.build/SignedDevice/Debug-iphoneos/MootMobile.app"

xcrun devicectl device process launch --device 40EE6E6F-2D65-53A2-BA70-6BAAA84159AA \
  --terminate-existing --console org.mootvoice.mobile --standalone-selftest
```

---

## 3. What Is Already Verified vs. What Codex Should Do Next

### Verified Passing (as of 2026-12-20)
- `cargo test` (`iphone/CoreDeviceRust`): **34/34 passed**.
- `swift test -j 2` (`iphone/`): **107/107 passed** (92 original + 7 `MootTunnelTests` + 8 `MootAgentTests`, 0 warnings).
- `Scripts/check --without-icon`: 6/6 MacPeer suites, 12/12 Catalyst smoke suites, full `iphoneos` & `iphonesimulator` builds (embedded `MootTunnel.appex` + statically linked `moot_cd_abi_version` + zero `XCUIApplication`/`MootDriver` in `MootMobile`).
- **Live on physical iPhone 13 (iOS 27.2.1) via wireless `devicectl`:**
  - `nativeLinked=true` (`libmoot_coredevice.a` C-ABI live on device)
  - `tunnelStateAfter=connected`, `vpnRouteAfter=active(interface: "utun8", localAddress: "10.7.1.1")`
  - `pairStart OK` (Rust responder bound & emitted `_remotepairing-pairable-host._tcp` TXT records)
  - `visionKeyConfigured=true model=openai/gpt-4.1-mini`

### Immediate Next Tasks for Codex (Priority Order)
1. **Replace OpenRouter/OpenAI HTTP Planner with Codex Subscription + Skydive WebRTC API (P0 — User Requirement)**
   - User explicitly requires **using ONLY their Codex / ChatGPT subscription** (which has Skydive access) — no separate OpenRouter/OpenAI API key.
   - Reference implementation (Apache-2.0): `JuanQuenga/skydive-ios` (`Examples/CellUseDemo/GlideAccount.swift`, `BrowserLogin.swift`, `GlideLive.swift`, `GlideCommands.swift`).
   - Add SPM dependency `https://github.com/stasel/WebRTC.git` (`exactVersion: 159.0.0`) to `iphone/project.yml`.
   - Implement Codex/ChatGPT OAuth sign-in (`https://auth.openai.com/oauth/authorize` + device flow `https://auth.openai.com/api/accounts/deviceauth/usercode`, `client_id: app_EMoamEEZ73f0CkXaXp7hrann`) with device-only Keychain token storage and automatic refresh.
   - Connect directly to `POST https://chatgpt.com/realtime/sd` (`type: "skydive"`, `transport: {type: "webrtc", dcid: 0, sdp}`) streaming live mic audio + CoreDevice PNG screenshots from `MootCoreDevice` and translating Skydive `computer.click` / `drag` / `scroll` / `text` / `press` / `ink` events directly into `CoreDevicePhoneDriver` (retaining `ActionFencer` / risk confirmation for Send/Pay/Delete).
2. **Hovering Floating Overlay (`AVPictureInPictureController`) + Always-Ready Wake Phrase Across Apps (P0 — User Requirement)**
   - Stock iOS forbids Android-style `SYSTEM_ALERT_WINDOW` overlays. Implement a **Picture-in-Picture (`AVPictureInPictureController` + `AVSampleBufferDisplayLayer`) floating status orb/pill** that hovers over every app (works on iPhone 13 without Dynamic Island!) paired with `UIBackgroundModes: audio` (`AVAudioSession` `.playAndRecord` + `.mixWithOthers`) so Moot stays alive in the background across app switches without ever needing to manually reopen the app.
   - Gate commands either via local `"Hey Moot"` wake-phrase detection (rotating `SFSpeechRecognizer` / audio VAD) or Skydive's continuous duplex voice session, with instant voice `"Stop"` / PiP pause control.
3. **Complete & Verify Live On-Device Pairing & CoreDevice Execution (P0)**
   - Live `--standalone-selftest` on 2026-12-20 confirmed `paired=false` on the iPhone 13 (`40EE6E6F-2D65-53A2-BA70-6BAAA84159AA`). Once the user completes the 1-time 6-digit Developer Mode pairing in *Phone → Standalone Phone Control → Pair this iPhone (Standalone)* + *Settings → Privacy & Security → Developer Mode → Moot*:
   - Run `--standalone-selftest` via `devicectl --console` and verify `driver.connect()` over `10.7.0.1:49152` (if `49152` isn't static on iOS 27.2.1, add `NWBrowser` / `NetServiceBrowser` discovery for `_remotepairing._tcp` to resolve the live port dynamically).
   - Verify live `captureFrame()`, `openApp`, `tap`, `swipe`, `typeText`, `pressHome`, and simultaneous live microphone audio.
4. **Extended Background Execution & Legacy XCUITest Cleanup (P1/P2)**
   - Wire `BGContinuedProcessingTask` (iOS 26+) + `ListeningWidget` status updates.
   - Once standalone CoreDevice + Skydive WebRTC + PiP overlay is proven E2E on hardware, remove the legacy XCUITest `Moot Trial` scaffolding (`iphone/Scripts/build-trial`, `iphone/Helper/*`, `iphone/App/CalculatorSession.swift`, `iphone/App/GestureCoach.swift`, `iphone/Lab/PhonePlan.swift`).
