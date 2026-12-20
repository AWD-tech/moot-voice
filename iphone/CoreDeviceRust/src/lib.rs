pub mod ffi;
pub mod pairing;
pub mod session;
pub mod transport;

#[cfg(test)]
mod tests {
    use super::ffi::*;
    use super::session::*;
    use std::ffi::CStr;

    #[test]
    fn norm_to_hid_bounds() {
        assert_eq!(norm_to_hid(0.0).unwrap(), 0);
        assert_eq!(norm_to_hid(1.0).unwrap(), 65535);
        assert_eq!(norm_to_hid(0.5).unwrap(), 32768);
        assert!(norm_to_hid(-0.01).is_err());
        assert!(norm_to_hid(1.01).is_err());
        assert!(norm_to_hid(f64::NAN).is_err());
    }

    #[test]
    fn bundle_id_validation() {
        assert_eq!(validate_bundle_id("com.apple.mobilenotes").unwrap(), "com.apple.mobilenotes");
        assert!(validate_bundle_id("").is_err());
        assert!(validate_bundle_id("notabundle").is_err());
        assert!(validate_bundle_id("com.bad id").is_err());
    }

    #[test]
    fn ascii_keycode_mapping() {
        assert!(can_type_direct_ascii("Hello World 123.-/"));
        assert!(!can_type_direct_ascii(""));
        assert!(!can_type_direct_ascii("café"));
        assert!(!can_type_direct_ascii("hello\nworld"));
        assert_eq!(direct_ascii_keycode(b'a'), Some((0x04, false)));
        assert_eq!(direct_ascii_keycode(b'A'), Some((0x04, true)));
        assert_eq!(direct_ascii_keycode(b'0'), Some((0x27, false)));
        assert_eq!(direct_ascii_keycode(b' '), Some((0x2c, false)));
    }

    #[test]
    fn ffi_abi_and_disconnected_guards() {
        assert_eq!(moot_cd_abi_version(), 1);
        assert!(!moot_cd_is_connected());
        let ptr = moot_cd_capture_png_json();
        let text = unsafe { CStr::from_ptr(ptr) }.to_str().unwrap().to_string();
        moot_cd_free_string(ptr);
        assert!(text.contains(r#""ok":false"#));
        assert!(text.contains("not connected"));
    }
}
