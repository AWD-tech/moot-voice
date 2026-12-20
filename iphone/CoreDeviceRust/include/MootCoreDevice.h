#ifndef MOOT_COREDEVICE_H
#define MOOT_COREDEVICE_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/// Returns the C-ABI version implemented by libmoot_coredevice.a (currently 1).
uint32_t moot_cd_abi_version(void);

/// Starts an on-device iOS 27 `_remotepairing-pairable-host._tcp` pairing listener.
/// Returns JSON: {"ok":true,"identifier":"...","port":12345,"txt":[["k","v"],...]}
/// Caller must free the returned string with `moot_cd_free_string`.
char *moot_cd_pair_start_json(const char *host_name_utf8);

/// Non-blocking poll of the active pairing attempt.
/// Returns JSON: {"state":"waiting"|"connected"|"code"|"paired"|"failed"|"idle", "pin":"...", "pairing_plist_b64":"...", "peer_id":"...", "error":"..."}
char *moot_cd_pair_poll_json(void);

/// Cancels and drops any active pairing listener.
void moot_cd_pair_cancel(void);

/// Connects to the phone's own RemotePairing/CoreDevice daemon via the embedded loopback tunnel
/// (typically 10.7.0.1:49152), using a previously saved base64-encoded pairing plist.
/// Never opens DisplayService audio/video streams so the iPhone microphone remains active.
/// Returns JSON: {"ok":true,"width":...,"height":...} or {"ok":false,"error":"..."}.
char *moot_cd_connect_json(const char *pairing_plist_b64, const char *host_ip, uint16_t port);

/// Returns true if an active CoreDevice RSD session is currently open.
bool moot_cd_is_connected(void);

/// Captures a fresh portrait PNG screenshot over persistent ScreenCaptureService.
/// Returns JSON: {"ok":true,"width":...,"height":...,"sha256":"...","png_b64":"..."}.
char *moot_cd_capture_png_json(void);

/// Launches any installed iOS app by bundle identifier via persistent AppService.
char *moot_cd_open_app_json(const char *bundle_id);

/// Sends a normalized [0,1] tap via UniversalHidService (50ms contact + release).
char *moot_cd_tap_json(double x_norm, double y_norm);

/// Sends a normalized [0,1] interpolated swipe with ease-out settle + release.
char *moot_cd_swipe_json(double x1, double y1, double x2, double y2, uint32_t duration_ms);

/// Types text via direct IndigoHid US-ASCII keycodes (<=128 ASCII chars, preserving clipboard)
/// or PasteboardService + Cmd+V fallback for Unicode/long text, with optional Return key.
char *moot_cd_type_text_json(const char *text_utf8, bool submit_return);

/// Presses the Home hardware button via IndigoHidService.
char *moot_cd_press_home_json(void);

/// Best-effort release of any held touchscreen contacts or keyboard modifiers.
char *moot_cd_release_all_json(void);

/// Tears down the active CoreDevice session and releases all held inputs.
void moot_cd_disconnect(void);

/// Frees a heap-allocated UTF-8 string returned by any `moot_cd_*_json` function.
void moot_cd_free_string(char *ptr);

#ifdef __cplusplus
}
#endif

#endif // MOOT_COREDEVICE_H
