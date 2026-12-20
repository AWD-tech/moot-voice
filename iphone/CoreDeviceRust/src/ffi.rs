//! C-ABI bridge executing all CoreDevice & TLS operations on a dedicated 4 MiB-stack worker thread
//! so iOS's 512 KiB GCD queues never overflow.

use std::ffi::{CStr, CString, c_char};
use std::sync::{Mutex, OnceLock};

use serde_json::{Value, json};

use crate::pairing::{ActivePairing, PairPollResponse};
use crate::session::CoreDeviceSession;

struct RuntimeState {
    runtime: tokio::runtime::Runtime,
    session: Option<CoreDeviceSession>,
    pairing: Option<ActivePairing>,
}

static STATE: OnceLock<Mutex<RuntimeState>> = OnceLock::new();

fn state() -> &'static Mutex<RuntimeState> {
    STATE.get_or_init(|| {
        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .thread_stack_size(4 * 1024 * 1024)
            .enable_all()
            .build()
            .expect("moot-coredevice tokio runtime");
        Mutex::new(RuntimeState {
            runtime,
            session: None,
            pairing: None,
        })
    })
}

/// Runs a closure on a dedicated 4 MiB-stack OS thread to guarantee stack safety from Swift/GCD.
fn on_large_stack<F, T>(f: F) -> T
where
    F: FnOnce() -> T + Send,
    T: Send,
{
    std::thread::scope(|s| {
        std::thread::Builder::new()
            .name("moot-cd-ffi".into())
            .stack_size(4 * 1024 * 1024)
            .spawn_scoped(s, f)
            .expect("spawn moot-cd-ffi")
            .join()
            .expect("join moot-cd-ffi")
    })
}

fn cstr_to_string(ptr: *const c_char) -> Result<String, String> {
    if ptr.is_null() {
        return Err("null string pointer".into());
    }
    unsafe { CStr::from_ptr(ptr) }
        .to_str()
        .map(ToOwned::to_owned)
        .map_err(|_| "invalid UTF-8 string".into())
}

fn json_to_cstr(val: Value) -> *mut c_char {
    let s = val.to_string();
    CString::new(s)
        .unwrap_or_else(|_| CString::new(r#"{"ok":false,"error":"nul byte in json"}"#).unwrap())
        .into_raw()
}

fn ok_val() -> Value {
    json!({ "ok": true })
}

fn err_val(msg: impl Into<String>) -> Value {
    json!({ "ok": false, "error": msg.into() })
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_abi_version() -> u32 {
    1
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_pair_start_json(host_name_utf8: *const c_char) -> *mut c_char {
    let host_name = if host_name_utf8.is_null() {
        "Moot".to_string()
    } else {
        match cstr_to_string(host_name_utf8) {
            Ok(s) => s,
            Err(e) => return json_to_cstr(err_val(e)),
        }
    };
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        guard.pairing = None;
        match ActivePairing::start(&host_name) {
            Ok((active, info)) => {
                guard.pairing = Some(active);
                serde_json::to_value(info).unwrap_or_else(|_| err_val("serialize failed"))
            }
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_pair_poll_json() -> *mut c_char {
    let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
    let Some(active) = guard.pairing.as_mut() else {
        return json_to_cstr(
            serde_json::to_value(PairPollResponse {
                state: "idle",
                pin: None,
                pairing_plist_b64: None,
                peer_id: None,
                error: None,
            })
            .unwrap(),
        );
    };
    let (resp, finished) = active.poll();
    if finished {
        guard.pairing = None;
    }
    json_to_cstr(serde_json::to_value(resp).unwrap_or_else(|_| json!({ "state": "failed" })))
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_pair_cancel() {
    let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
    guard.pairing = None;
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_connect_json(
    pairing_plist_b64: *const c_char,
    host_ip: *const c_char,
    port: u16,
) -> *mut c_char {
    let plist = match cstr_to_string(pairing_plist_b64) {
        Ok(s) => s,
        Err(e) => return json_to_cstr(err_val(e)),
    };
    let ip = match cstr_to_string(host_ip) {
        Ok(s) => s,
        Err(e) => return json_to_cstr(err_val(e)),
    };
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        guard.session = None;
        let res = guard
            .runtime
            .block_on(CoreDeviceSession::connect(&plist, &ip, port));
        match res {
            Ok((session, width, height)) => {
                guard.session = Some(session);
                json!({ "ok": true, "width": width, "height": height })
            }
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_is_connected() -> bool {
    let guard = state().lock().unwrap_or_else(|e| e.into_inner());
    guard.session.is_some()
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_capture_png_json() -> *mut c_char {
    let val = on_large_stack(|| {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.capture_png()) {
            Ok(cap) => json!({
                "ok": true,
                "width": cap.width,
                "height": cap.height,
                "sha256": cap.sha256,
                "png_b64": cap.png_b64
            }),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_open_app_json(bundle_id: *const c_char) -> *mut c_char {
    let bundle = match cstr_to_string(bundle_id) {
        Ok(s) => s,
        Err(e) => return json_to_cstr(err_val(e)),
    };
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.open_app(&bundle)) {
            Ok(()) => ok_val(),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_tap_json(x_norm: f64, y_norm: f64) -> *mut c_char {
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.tap(x_norm, y_norm)) {
            Ok(()) => ok_val(),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_swipe_json(
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    duration_ms: u32,
) -> *mut c_char {
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.swipe(x1, y1, x2, y2, duration_ms)) {
            Ok(()) => ok_val(),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_type_text_json(
    text_utf8: *const c_char,
    submit_return: bool,
) -> *mut c_char {
    let text = match cstr_to_string(text_utf8) {
        Ok(s) => s,
        Err(e) => return json_to_cstr(err_val(e)),
    };
    let val = on_large_stack(move || {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.type_text(&text, submit_return)) {
            Ok(()) => ok_val(),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_press_home_json() -> *mut c_char {
    let val = on_large_stack(|| {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        let Some(sess) = session.as_mut() else {
            return err_val("not connected");
        };
        match runtime.block_on(sess.press_home()) {
            Ok(()) => ok_val(),
            Err(e) => err_val(e),
        }
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_release_all_json() -> *mut c_char {
    let val = on_large_stack(|| {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        if let Some(sess) = session.as_mut() {
            runtime.block_on(sess.release_all());
        }
        ok_val()
    });
    json_to_cstr(val)
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_disconnect() {
    on_large_stack(|| {
        let mut guard = state().lock().unwrap_or_else(|e| e.into_inner());
        let RuntimeState {
            runtime, session, ..
        } = &mut *guard;
        if let Some(mut sess) = session.take() {
            runtime.block_on(sess.release_all());
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn moot_cd_free_string(ptr: *mut c_char) {
    if !ptr.is_null() {
        unsafe {
            let _ = CString::from_raw(ptr);
        }
    }
}
