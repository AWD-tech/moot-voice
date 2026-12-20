# Moot for iPhone — Engineering Audit & Comparative Findings

> Living engineering log for the `codex/moot-iphone` branch. Records empirical findings from the codebase, comparisons against working mobile agent demos and repositories, and architectural decisions going forward.

---

## Finding 1 · Baseline Readiness Audit (2026-12-18)

**Estimated readiness for a daily-driver hands-free iPhone assistant:** ~25%

### What is genuinely solid
- **Safety and verification discipline:** Cryptographically signed gesture proofs, single-use tokens, fail-closed checks, Keychain device-only credentials, and zero blind retries on uncertain actions.
- **Local plumbing:** SwiftUI shell (`MootMobile`), local Woof TTS port, clean unit/Catalyst test harnesses for state machines, drafts, and callback replay protection.

### Core gaps & blockers
- **Unshippable execution tether:** Cross-app automation relies on a patched `XCUITest` runner (`Moot Trial`, derived from Stardive's `vendor/iCTRL`) requiring Developer Mode, development re-signing, and a Mac (`iphone/Scripts/start-trial`) to boot the runner; breaks across device reboots and cannot pass App Store Review.
- **Unverified real-world flows:** Per [`iphone/README.md`](../iphone/README.md#L233), most passing checks inject fake transcripts and synthetic callbacks. Live microphone, background speech, wake phrases, real Shortcuts workflows, VoiceOver, pairing revocation, and unplugged cold starts remain unverified.
- **Narrow, brittle automation:** Only a tiny subset of actions work beyond launching apps (Calculator arithmetic, Clock tabs, bespoke X/Instagram/YouTube heuristics, and rigid gesture replay).

---

## Finding 2 · Why Working Demos Succeed Where Moot Stalls (2026-12-19)

Comparison against three viral mobile Skydive demos shared on X:
- `@HaiPro_X` (`https://x.com/haipro_x/status/2133893588857884965`)
- `@eiioth` — Eliot Hertenstein (`https://x.com/eiioth/status/2133697860952862933`)
- `@juan_quenga` (`https://x.com/juan_quenga/status/2133795999378448621`)

### 1. Platform split: Android OS vs. sideloaded iOS

| Demo | Platform | Verified facts | Technical architecture (verified + estimated) |
| :--- | :--- | :--- | :--- |
| **`@HaiPro_X`** | **Android (TakuOS)** | Author explicitly states he ported Skydive to a custom Android OS (`@TheTakuAI`) with background execution on a separate display and full Android stack access. | **Not comparable to stock iOS.** Custom Android 17 ROM provides native `VirtualDisplay`, OS-level `AccessibilityService` / `InputManager` input injection, and SurfaceFlinger frame capture with no sandbox wall or test runner. |
| **`@eiioth` & `@juan_quenga`** | **iOS (sideloaded)** | `@juan_quenga` confirms: *"using the Skydive API's on the backend, so it's not an official client."* Eliot's build is not App Store eligible (distributed via AppDrop sideloading) and adapts OpenAI's **Skydive** real-time agent. | **Brain:** Proxied/reverse-engineered OpenAI Skydive real-time full-duplex video + audio endpoint (GPT-6.1 Terra class; ~17–26× faster than screenshot-turn loops, ~300 actions/min).<br>**Eyes:** Continuous screen capture (e.g., `ReplayKit` Broadcast Upload Extension) streaming live frames from any foreground app without app-switching.<br>**Hands (deduction):** Public iOS Accessibility APIs *cannot* inject cross-app taps (despite Grok's claim). On non-jailbroken sideloaded iOS, input injection uses either (a) an in-process WDA/XCUITest/iCTRL automation runner (similar to Poki's `InProcessWDA.swift`, documented in [`docs/iphone.md`](iphone.md#L29-L30)), (b) a local `dvt`/tunnel or Mac/server-relayed bridge, or (c) virtual Bluetooth HID / private `IOHIDEvent` entitlements. |

**Key observation:** Neither iOS demo solved App Store distribution. Both accepted sideloading and focused on a fast, general vision-action loop.

### 2. Empirical proof of why Moot's current architecture fails

Moot already uses the same underlying iOS execution engine family as Stardive (`vendor/iCTRL`), yet cannot execute general tasks like ordering Starbucks or typing into arbitrary apps. The bottlenecks are directly visible in `codex/moot-iphone`:

1. **Generic runner primitives were deliberately stripped out**
   - [`iphone/Scripts/build-trial`](../iphone/Scripts/build-trial#L19-L21) fetches `DanielOu1208/stardive` (`vendor/iCTRL`), which already supports generic `tap`, `swipe`, `typeText`, screenshots, and video streaming.
   - [`iphone/Scripts/build-trial`](../iphone/Scripts/build-trial#L123-L138), [`L242`](../iphone/Scripts/build-trial#L242), and [`L297`](../iphone/Scripts/build-trial#L297) strip generic RPCs, disable stream tickets (`consumeStreamTicket -> false`), restrict the server to 3 methods (`moot_ready`, `moot_action`, `moot_disconnect`), and route all execution solely through `CalculatorTrial.run(params)`.
   - **Consequence:** Moot pays 100% of the sideloaded `XCUITest` distribution cost while discarding ~95% of its automation capability.

2. **Blind regex + integer-menu router instead of a Vision-Action loop**
   - Moot never sends full screenshots to a vision model ([`iphone/Helper/Calculator.swift:165`](../iphone/Helper/Calculator.swift#L165), [`iphone/README.md:88`](../iphone/README.md#L88)) — only up to 90 chars of OCR text ([`iphone/Lab/PhonePlan.swift:38`](../iphone/Lab/PhonePlan.swift#L38)) or a 280-char caption ([`L46`](../iphone/Lab/PhonePlan.swift#L46)).
   - Prompts are capped at **500 characters** ([`iphone/App/AutomationProvider.swift:83`](../iphone/App/AutomationProvider.swift#L83)) and sent to `openrouter/free` with `reasoning: effort: none` ([`L90-L92`](../iphone/App/AutomationProvider.swift#L90-L92)).
   - The model may only emit a **single integer** selecting from a hardcoded menu ([`iphone/Lab/PhonePlan.swift:39-57`](../iphone/Lab/PhonePlan.swift#L39-L57)), and commands containing `order`, `pay`, `send`, `type`, `reply`, `post`, `like`, or `search` immediately return `nil` ([`L14`](../iphone/Lab/PhonePlan.swift#L14)).
   - Of 43 apps listed in [`iphone/Lab/DeviceCommand.swift`](../iphone/Lab/DeviceCommand.swift#L3-L46), ~38 can only be foregrounded (`app.activate()`); no general `tap` or `typeText` primitive is exposed to a planner.

3. **Brittle per-app heuristics and UI kill-switches instead of visual grounding**
   - [`iphone/Helper/ProfileTrial.swift`](../iphone/Helper/ProfileTrial.swift) is 633 lines of fragile Instagram-specific grid/heart logic; `FeedTrial.swift` infers X button positions from playback-time geometry.
   - [`iphone/Helper/GestureTrial.swift`](../iphone/Helper/GestureTrial.swift#L30-L39) matches controls using 12×12 grayscale crops (144 bytes) + hashed labels, and **hard-aborts (`return nil`) if any `.alert`, `.keyboard`, `.sheet`, `.popover`, or `.menu` is visible** ([`L105`](../iphone/Helper/GestureTrial.swift#L105)). Any real workflow requiring a menu, modal sheet, or text entry is structurally blocked.

4. **App-switching ping-pong & blocking sleeps vs. persistent duplex streaming**
   - Every API call constructs a fresh ephemeral `URLSession` ([`iphone/App/AutomationProvider.swift:94-99`](../iphone/App/AutomationProvider.swift#L94-L99)), and `profile()` polls a local JSON file every 250ms up to 35s ([`L24-L39`](../iphone/App/AutomationProvider.swift#L24-L39)).
   - Actions require `org.mootvoice.mobile` in the foreground to start ([`iphone/Helper/Calculator.swift:55`](../iphone/Helper/Calculator.swift#L55)), switch to the target app, block on `Thread.sleep(0.32)` + `4 × 0.45s` verification loops ([`iphone/Helper/GestureTrial.swift:127-148`](../iphone/Helper/GestureTrial.swift#L127-L148)), and switch back to Moot (`moot.activate()`). Measured latency: **4.44s** just to switch to Clock Stopwatch ([`iphone/README.md:218`](../iphone/README.md#L218)).

5. **Root strategic cause: straddling two contradictory lanes**
   - Moot combined **App Store consumer handcuffs** (no cloud screenshots, no arbitrary tap/type, fail-closed on sheets/keyboards, step-by-step foreground confirmation, free text-only LLM) with a **sideloaded XCUITest runner** that can never ship on the App Store.
   - Working demos commit to one lane: a sideloaded power-user agent with live screen streaming + general tap/swipe/type + fast multimodal vision-action model + lightweight interruption guardrails (e.g., 3-second cancel countdown for destructive actions and instant voice `"Stop"`).

---

## Finding 3 · Code Teardown of 3 Working Repos & The Proper Solution (2026-12-19)

Direct inspection of three working iPhone automation repositories:
- [`JuanQuenga/skydive-ios`](https://github.com/JuanQuenga/skydive-ios) (Apache-2.0 · Swift 6 + Rust `DeviceHub`)
- [`softwarecorporation/praefectus`](https://github.com/softwarecorporation/praefectus) (ISC · Rust CoreDevice + Ed25519 fenced execution)
- [`PallavAg/mobile-dive`](https://github.com/PallavAg/mobile-dive) (MIT · Swift + Rust forks of `RoamRun` & `iphone-control`)

### 1. The core technical revelation: **Zero XCUITest**

None of the three working repos rely on an `XCUITest` runner (`iCTRLUITests` / `Moot Trial`). All three instead drive Apple's built-in **CoreDevice / RemotePairing** developer services (Developer Mode, port `49152` + dynamic CoreDevice channels) for live screen capture, arbitrary `tap`/`swipe`/`Home`, hardware HID `type_text`, and app launches:

1. **On-device standalone trick (`skydive-ios` & `praefectus`):** An embedded **`NEPacketTunnelProvider` loopback VPN** (`CellUseTunnel`, reflecting `10.7.1.1/32 ↔ 10.7.0.1/32` on the same iPhone) lets the phone talk to its own RemotePairing daemon after a one-time 6-digit code in *Settings → Privacy & Security → Developer Mode*. No Mac needed after pairing, no XCUITest runner dying on reboot.
2. **Mac-relayed TestFlight trick (`mobile-dive`):** The iOS app is a clean **15 fps HEVC screen + mic streamer** (already on TestFlight) paired over Wi-Fi/Tailscale to a Mac app that runs `RoamRun` + `iphone-control` CoreDevice control and drives the phone remotely.

### 2. Side-by-side comparison

| Dimension | `skydive-ios` | `praefectus` | `mobile-dive` | `moot-iphone` (current) |
| :--- | :--- | :--- | :--- | :--- |
| **Control transport (Hands)** | On-device CoreDevice via embedded loopback VPN (`CellUseTunnel` + `DeviceHub`) | Rust CoreDevice via external loopback VPN + USB pairing export | Mac drives iPhone via CoreDevice (`RoamRun` + `iphone-control`) over Wi-Fi/Tailscale | Patched `iCTRL` XCUITest (`Moot Trial`) with generic RPCs stripped out |
| **Screen input (Eyes)** | Live on-device frame stream + WebRTC | CoreDevice screenshots with pixel checks | 15 fps 1.6 Mbps HEVC stream to Mac | Local OCR (≤90 chars) & 12×12 grayscale crops; no full screenshots to model |
| **Mac needed at runtime?** | **No** (standalone after pairing) | Setup via USB/external VPN; experimental on-device | **Yes** (Mac runs viewer + Skydive/CLI) | **Yes** (to boot/revive `Moot Trial` after stops/reboots) |
| **Model / Agent Loop** | Unofficial OpenAI Skydive WebRTC + modular `CellUse` Swift SDK (bring any agent) | Model-agnostic Rust library/CLI | Official ChatGPT desktop Skydive or Mac CLI | `openrouter/free` (`reasoning: none`), 500-char prompt, single-integer menu |
| **Safety model** | Live Activity, Pause/Stop, input bounds, release-all on partial failure | Ed25519 authority + observation-fenced execution + `retry_safe: false` | Authenticated TLS probe, explicit stop/lock teardown, manual takeover | Over-restricted primitives (aborts on any `.keyboard`/`.sheet`/`.menu`) |
| **Distribution** | Sideload (paid Apple Dev team for Network Extensions; iOS 27) | Source build (experimental; external VPN) | **TestFlight** for iOS app + Mac app | Sideload + Mac-booted test runner |

### 3. The Proper Solution for Moot for iPhone

Stop investing in `Moot Trial` (`XCUITest`), `ProfileTrial.swift`, `FeedTrial.swift`, `GestureTrial.swift`, and `PhonePlan.swift`'s regex/integer router. Rebuild around three clean layers separated by a transport-agnostic `PhoneDriver` interface (`captureFrame`, `openApp`, `tap`, `swipe`, `typeText`, `pressHome`):

#### Step 1 · Replace the Transport (Pick One Primary Lane)
- **Option A — Standalone iPhone Agent (recommended if unplugged phone-only is the goal):**
  - Integrate **`CellUseTunnel` + `CellUseRuntime`** (`JuanQuenga/skydive-ios`, Apache-2.0) for embedded loopback `NEPacketTunnelProvider` + on-device CoreDevice control on iOS 27.
  - Trade-off: requires paid Apple Developer team (Network Extensions), sideloading, and displaces Tailscale while active.
- **Option B — Unified Mac + iPhone Companion (recommended if TestFlight + Tailscale + Mac Moot synergy is the goal):**
  - Adopt **`mobile-dive`'s split**: keep `MootMobile` as a clean TestFlight-ready iOS app streaming HEVC screen + mic to Mac Moot over Wi-Fi/Tailscale, and embed **`RoamRun` + `iphone-control`** (MIT) CoreDevice control inside Mac Moot.
  - Trade-off: requires Mac awake on Wi-Fi or Tailscale, but unlocks heavy local/cloud models, no VPN conflict, and clean iOS distribution.

#### Step 2 · Replace the Brain with a General 6-Primitive Vision-Action Loop
- Feed fresh downscaled screenshots (`~804px` portrait) + live voice intent to a real vision-capable computer-use model (BYOK OpenRouter/OpenAI/Anthropic/Gemini vision or Realtime multimodal stream — **not** text-only `openrouter/free`, and treat unofficial Skydive endpoints only as an optional adapter since OpenAI can break them).
- Expose **6 general primitives** (`open_app`, `tap`, `swipe`, `type_text`, `press_home`, `done`/`ask_user`) instead of per-app Instagram/X/Calculator scripts.

#### Step 3 · Keep Moot's Safety Edge via Risk-Tiered Fencing (Not Primitive Crippling)
- Borrow **`praefectus`'s fencing model**: bind every dispatched action to a fresh observation hash/timestamp, enforce `retry_safe: false` on uncertain outcomes, and release-all/abort on lock or interruption.
- **Tier risk instead of blocking UI elements:** allow keyboards, menus, and sheets; execute low-risk actions (open, scroll, navigate, type draft) directly with Live Activity + instant voice `"Stop"`; gate only high-risk actions (send, pay, buy, delete, publish, auth) with an explicit confirmation prompt.

---

## Finding 4 · Standalone iOS Implementation & Build Verification (2026-12-19)

Implemented the standalone (zero-XCUITest, zero-Mac-at-runtime) architecture directly on `codex/moot-iphone`:

### New modules & integration
1. **`MootTunnel` (`iphone/Tunnel/`, `iphone/TunnelExtension/`, `iphone/Config/Moot{Mobile,Tunnel}.entitlements`)**
   - Embedded `NEPacketTunnelProvider` app extension (`org.mootvoice.mobile.tunnel`) reflecting `/32` IPv4 TCP/UDP packets (`10.7.1.1 ↔ 10.7.0.1`) with `excludedRoutes = [.default()]` and zero checksum recalculation.
   - `MootTunnelController` (`NETunnelProviderManager`) + `VPNRouteCheck` (`utun*` route probe).
2. **`MootCoreDevice` (`iphone/CoreDeviceRust/`)**
   - MIT-compatible pure-Rust CoreDevice + RemotePairing staticlib (`libmoot_coredevice.a`, packaged as `.build/MootCoreDevice.xcframework` for `aarch64-apple-ios` and `aarch64-apple-ios-sim`).
   - Hardened Ed25519 device-authenticated pair-verify, TLS 1.2 PSK, CDTunnel, and iOS 27 on-device `_remotepairing-pairable-host._tcp` 6-digit PIN pairing.
   - Persistent RSD session (`ScreenCaptureServiceClient`, `UniversalHidServiceClient`, `IndigoHidClient`, `AppServiceClient`, `PasteboardServiceClient`) **without** `DisplayServiceClient` audio/video streaming so iOS microphone input stays live.
   - Dedicated 4 MiB-stack worker thread for all C-ABI calls so iOS's 512 KiB GCD worker stacks cannot overflow.
3. **`MootAgent` (`iphone/Agent/`)**
   - Transport-agnostic `PhoneDriver` + 6-primitive `AgentAction` (`openApp`, `tap`, `swipe`, `typeText`, `pressHome`, `wait`/`done`/`askUser`).
   - Praefectus-inspired `OperationLedger` (durable append-only JSONL at-most-once claims with crash recovery -> `outcomeUnknown` / `retrySafe == false`) and `ActionFencer` (30s observation TTL, 15m session lease, strict pre-dispatch pixel/geometry verification on high-risk actions, mandatory `releaseAll()` on mid-flight error/cancel).
   - `VisionAutomationClient` supporting OpenRouter & OpenAI real vision models (`openai/gpt-4.1-mini`, `google/gemini-2.5-flash`, `anthropic/claude-sonnet-4`) with ~804px JPEG downscaling and persistent pooled `URLSession`.
   - `AgentLoop` with risk-tiered approval gates (`RiskClassifier` never allows the model to downgrade heuristic risk and never globally blocks keyboards/sheets/menus).
4. **App wiring (`iphone/App/CoreDeviceBridge.swift`, `StandaloneAgentSession.swift`, `StandaloneControlView.swift`, `AutomationProvider.swift`, `ProviderSettings.swift`, `Assistant.swift`, `MootApp.swift`, `ControlView.swift`)**
   - Phone tab surfaces 3-step Standalone Phone Control (Local Loopback Tunnel → Developer Mode 6-digit PIN Pairing → Ready + live step feed & Stop).
   - Talk & hands-free voice automatically route general phone tasks into `StandaloneAgentSession` when connected with a vision API key, presenting `AgentApprovalSheet` only for `.external` / `.destructive` actions.

### Verified locally (Xcode 26.6 · iOS 26.5 SDK · Rust 1.95.0 · XcodeGen 2.46.0)
- `cargo test` (`iphone/CoreDeviceRust`): **34/34 passed** (0 failed).
- `iphone/CoreDeviceRust/build.sh`: Cross-compiled `libmoot_coredevice.a` for `aarch64-apple-ios` & `aarch64-apple-ios-sim` and produced `.build/MootCoreDevice.xcframework`.
- `swift test -j 2` (`iphone/`): **107/107 passed** (92 existing + 7 `MootTunnelTests` + 8 `MootAgentTests`, 0 warnings).
- `iphone/Scripts/check --without-icon`: Passed all 6 MacPeer suites, all 12 Catalyst smoke groups, and full `iphoneos` + `iphonesimulator` Xcode builds confirming `MootTunnel.appex` embedding, `moot_cd_abi_version` static linking, `Metadata.appintents`, and zero `XCUIApplication`/`MootDriver` symbols in `MootMobile`.

### Verified live on physical iPhone 13 (iOS 27.2.1 · wireless `devicectl`, 2026-12-20)
- Signed with paid Apple Developer team `9W9W69669V` (`org.mootvoice.mobile` + `org.mootvoice.mobile.tunnel` Packet Tunnel provisioning + `ListeningWidget`), installed and launched wirelessly on physical **iPhone 13 (iOS 27.2.1)**.
- `--standalone-selftest` live hardware results:
  - `nativeLinked=true` (`libmoot_coredevice.a` C-ABI loaded and responded on `arm64` iOS 27.2.1).
  - `tunnelStateAfter=connected` and `vpnRouteAfter=active(interface: "utun8", localAddress: "10.7.1.1")` — embedded `MootTunnel.appex` started live on device and routed `10.7.0.1:49152` through `utun8`.
  - `pairStart OK` — Rust 4 MiB-stack iOS 27 `_remotepairing-pairable-host._tcp` responder bound cleanly and emitted TXT keys `["name", "identifier", "authTag", "model", "flags", "ver", "minVer"]`.
  - `visionKeyConfigured=true model=openai/gpt-4.1-mini` — Keychain vision API key loaded cleanly.
- Added local `UNUserNotificationCenter` banner delivery for the 6-digit pairing PIN so the code appears over *Settings → Privacy & Security → Developer Mode* when Moot is backgrounded.

### Remaining physical-device verification
- Complete the one-time 6-digit PIN entry in *Settings → Privacy & Security → Developer Mode → Moot* (requires owner interaction on-device).
- After pairing is saved, re-run `--standalone-selftest` (or a live voice request in Talk while unplugged from the Mac) to verify `10.7.0.1:49152` Ed25519 pair-verify + RSD `ScreenCaptureService` + `AppService` + HID `tap`/`typeText` + active microphone simultaneously.


