//! Persistent on-device CoreDevice RSD session over the embedded loopback VPN tunnel.
//! Deliberately avoids `DisplayServiceClient` audio/video streaming so iOS microphone input
//! remains active during voice-controlled sessions.

use std::io::Cursor;
use std::net::{IpAddr, SocketAddr};
use std::time::Duration;

use base64::Engine;
use idevice::ReadWrite;
use idevice::core_device::{
    AppServiceClient, ButtonState, ImageFormat, IndigoHidClient, KeyboardUsage,
    PasteboardServiceClient, ScreenCaptureServiceClient, TOUCHSCREEN_STATE_CONTACT,
    TOUCHSCREEN_STATE_RELEASE, UniversalHidServiceClient,
};
use idevice::rsd::RsdHandshake;
use idevice::tcp::{adapter::Adapter, handle::AdapterHandle};
use sha2::{Digest, Sha256};

use crate::transport::{
    RemotePairingClient, RpPairingFile, RpPairingSocket, connect_tls_psk_tunnel_native,
};

type Wire = Box<dyn ReadWrite>;

const IO_TIMEOUT: Duration = Duration::from_secs(10);

pub struct CapturedPng {
    pub width: u32,
    pub height: u32,
    pub sha256: String,
    pub png_b64: String,
}

pub struct CoreDeviceSession {
    adapter: AdapterHandle,
    rsd: RsdHandshake,
    _pairing: RemotePairingClient<RpPairingSocket<tokio::net::TcpStream>>,
    capture: ScreenCaptureServiceClient<Wire>,
    hid: UniversalHidServiceClient<Wire>,
    indigo: Option<IndigoHidClient<Wire>>,
    app_service: Option<AppServiceClient<Wire>>,
    last_contact: Option<(u16, u16)>,
}

pub fn norm_to_hid(norm: f64) -> Result<u16, String> {
    if !norm.is_finite() || !(0.0..=1.0).contains(&norm) {
        return Err(format!("coordinate {norm} outside [0, 1]"));
    }
    Ok((norm * f64::from(u16::MAX)).round().clamp(0.0, 65535.0) as u16)
}

pub fn validate_bundle_id(bundle_id: &str) -> Result<&str, String> {
    let trimmed = bundle_id.trim();
    if trimmed.is_empty()
        || trimmed.len() > 160
        || !trimmed.contains('.')
        || !trimmed
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-' | b'_'))
    {
        return Err("invalid bundle identifier".into());
    }
    Ok(trimmed)
}

/// Maps printable US-ASCII characters supported by direct Indigo HID keycodes (without clipboard overwrite).
pub fn direct_ascii_keycode(byte: u8) -> Option<(u64, bool)> {
    match byte {
        b' ' => Some((0x2c, false)),
        b'-' => Some((0x2d, false)),
        b'.' => Some((0x37, false)),
        b'/' => Some((0x38, false)),
        b'0' => Some((0x27, false)),
        b'1'..=b'9' => Some((u64::from(byte - b'1' + 0x1e), false)),
        b'a'..=b'z' => Some((u64::from(byte - b'a' + 0x04), false)),
        b'A'..=b'Z' => Some((u64::from(byte - b'A' + 0x04), true)),
        _ => None,
    }
}

pub fn can_type_direct_ascii(text: &str) -> bool {
    !text.is_empty()
        && text.len() <= 128
        && text.bytes().all(|b| direct_ascii_keycode(b).is_some())
}

fn decode_png_dimensions(png: &[u8]) -> Result<(u32, u32), String> {
    let mut decoder = png::Decoder::new(Cursor::new(png));
    decoder.set_limits(png::Limits {
        bytes: 64 * 1024 * 1024,
    });
    let reader = decoder
        .read_info()
        .map_err(|e| format!("invalid PNG header: {e}"))?;
    let info = reader.info();
    Ok((info.width, info.height))
}

impl CoreDeviceSession {
    pub async fn connect(
        pairing_plist_b64: &str,
        host_ip: &str,
        port: u16,
    ) -> Result<(Self, u32, u32), String> {
        let plist_bytes = base64::engine::general_purpose::STANDARD
            .decode(pairing_plist_b64.trim())
            .map_err(|e| format!("invalid pairing base64: {e}"))?;
        let mut record = RpPairingFile::from_bytes(&plist_bytes)
            .map_err(|e| format!("invalid pairing plist: {e}"))?;
        if record.peer_identity.is_none() {
            return Err("pairing record lacks verified device Ed25519 identity".into());
        }
        let ip: IpAddr = host_ip
            .trim()
            .parse()
            .map_err(|e| format!("invalid host IP '{host_ip}': {e}"))?;
        let endpoint = SocketAddr::new(ip, port);

        let stream = tokio::time::timeout(IO_TIMEOUT, tokio::net::TcpStream::connect(endpoint))
            .await
            .map_err(|_| "TCP connect to RemotePairing timed out".to_string())?
            .map_err(|e| format!("TCP connect failed: {e}"))?;

        let mut pairing = RemotePairingClient::new(RpPairingSocket::new(stream), "moot");
        tokio::time::timeout(IO_TIMEOUT, pairing.handshake(true))
            .await
            .map_err(|_| "RemotePairing handshake timed out".to_string())?
            .map_err(|e| format!("RemotePairing handshake failed: {e}"))?;
        tokio::time::timeout(IO_TIMEOUT, pairing.validate_pairing(&mut record))
            .await
            .map_err(|_| "RemotePairing pair-verify timed out".to_string())?
            .map_err(|e| format!("RemotePairing pair-verify failed: {e}"))?;

        let tunnel_port = tokio::time::timeout(IO_TIMEOUT, pairing.create_tcp_listener())
            .await
            .map_err(|_| "createListener timed out".to_string())?
            .map_err(|e| format!("createListener failed: {e}"))?;

        let tunnel_stream = tokio::time::timeout(
            IO_TIMEOUT,
            tokio::net::TcpStream::connect(SocketAddr::new(ip, tunnel_port)),
        )
        .await
        .map_err(|_| "CDTunnel TCP connect timed out".to_string())?
        .map_err(|e| format!("CDTunnel TCP connect failed: {e}"))?;

        let tunnel = tokio::time::timeout(
            IO_TIMEOUT,
            connect_tls_psk_tunnel_native(tunnel_stream, pairing.encryption_key()),
        )
        .await
        .map_err(|_| "CDTunnel TLS-PSK handshake timed out".to_string())?
        .map_err(|e| format!("CDTunnel TLS-PSK failed: {e}"))?;

        let info = tunnel.info.clone();
        let client_ip: IpAddr = info
            .client_address
            .parse()
            .map_err(|_| "invalid tunnel client address".to_string())?;
        let server_ip: IpAddr = info
            .server_address
            .parse()
            .map_err(|_| "invalid tunnel server address".to_string())?;

        let mut adapter = Adapter::new(Box::new(tunnel.into_inner()), client_ip, server_ip)
            .to_async_handle();

        let rsd_stream = tokio::time::timeout(IO_TIMEOUT, adapter.connect(info.server_rsd_port))
            .await
            .map_err(|_| "RSD connect timed out".to_string())?
            .map_err(|e| format!("RSD connect failed: {e}"))?;

        let mut rsd = tokio::time::timeout(IO_TIMEOUT, RsdHandshake::new(rsd_stream))
            .await
            .map_err(|_| "RSD handshake timed out".to_string())?
            .map_err(|e| format!("RSD handshake failed: {e}"))?;

        let capture: ScreenCaptureServiceClient<Wire> =
            tokio::time::timeout(IO_TIMEOUT, rsd.connect(&mut adapter))
                .await
                .map_err(|_| "ScreenCapture connect timed out".to_string())?
                .map_err(|e| format!("ScreenCapture service unavailable: {e}"))?;

        let hid: UniversalHidServiceClient<Wire> =
            tokio::time::timeout(IO_TIMEOUT, rsd.connect(&mut adapter))
                .await
                .map_err(|_| "UniversalHid connect timed out".to_string())?
                .map_err(|e| format!("UniversalHid service unavailable: {e}"))?;

        let indigo: Option<IndigoHidClient<Wire>> =
            tokio::time::timeout(IO_TIMEOUT, rsd.connect(&mut adapter))
                .await
                .ok()
                .and_then(Result::ok);

        let app_service: Option<AppServiceClient<Wire>> =
            tokio::time::timeout(IO_TIMEOUT, rsd.connect(&mut adapter))
                .await
                .ok()
                .and_then(Result::ok);

        let mut session = Self {
            adapter,
            rsd,
            _pairing: pairing,
            capture,
            hid,
            indigo,
            app_service,
            last_contact: None,
        };

        // Initial screenshot verifies screen capture readiness and reports dimensions.
        let initial = session.capture_png().await?;
        Ok((session, initial.width, initial.height))
    }

    pub async fn capture_png(&mut self) -> Result<CapturedPng, String> {
        let png = tokio::time::timeout(
            IO_TIMEOUT,
            self.capture.take_screenshot(None, ImageFormat::Png),
        )
        .await
        .map_err(|_| "screenshot capture timed out".to_string())?
        .map_err(|e| format!("screenshot capture failed: {e}"))?;

        let (width, height) = decode_png_dimensions(&png)?;
        let sha256 = hex::encode(Sha256::digest(&png));
        let png_b64 = base64::engine::general_purpose::STANDARD.encode(&png);
        Ok(CapturedPng {
            width,
            height,
            sha256,
            png_b64,
        })
    }

    pub async fn open_app(&mut self, bundle_id: &str) -> Result<(), String> {
        let bundle = validate_bundle_id(bundle_id)?;
        if self.app_service.is_none() {
            let client: AppServiceClient<Wire> =
                tokio::time::timeout(IO_TIMEOUT, self.rsd.connect(&mut self.adapter))
                    .await
                    .map_err(|_| "AppService connect timed out".to_string())?
                    .map_err(|e| format!("AppService unavailable: {e}"))?;
            self.app_service = Some(client);
        }
        let service = self.app_service.as_mut().unwrap();
        tokio::time::timeout(
            Duration::from_secs(5),
            service.launch_application(bundle, &[], false, false, None, None, None),
        )
        .await
        .map_err(|_| "launch_application timed out".to_string())?
        .map_err(|e| format!("launch_application failed: {e}"))?;
        Ok(())
    }

    pub async fn tap(&mut self, x_norm: f64, y_norm: f64) -> Result<(), String> {
        let x = norm_to_hid(x_norm)?;
        let y = norm_to_hid(y_norm)?;
        self.last_contact = Some((x, y));
        self.hid
            .send_touchscreen(TOUCHSCREEN_STATE_CONTACT, x, y, None)
            .await
            .map_err(|e| format!("tap contact failed: {e}"))?;
        tokio::time::sleep(Duration::from_millis(50)).await;
        let res = self
            .hid
            .send_touchscreen(TOUCHSCREEN_STATE_RELEASE, x, y, None)
            .await
            .map_err(|e| format!("tap release failed: {e}"));
        self.last_contact = None;
        res
    }

    pub async fn swipe(
        &mut self,
        x1: f64,
        y1: f64,
        x2: f64,
        y2: f64,
        duration_ms: u32,
    ) -> Result<(), String> {
        let sx = f64::from(norm_to_hid(x1)?);
        let sy = f64::from(norm_to_hid(y1)?);
        let ex = f64::from(norm_to_hid(x2)?);
        let ey = f64::from(norm_to_hid(y2)?);
        let steps: u32 = 16;
        let clamped_ms = duration_ms.clamp(150, 2000);
        let step_ms = u64::from((clamped_ms / steps).max(8));

        for i in 0..=steps {
            let linear = f64::from(i) / f64::from(steps);
            // Quadratic ease-out to minimize unwanted inertial fling overshoot.
            let eased = linear * (2.0 - linear);
            let cx = (sx + (ex - sx) * eased).round().clamp(0.0, 65535.0) as u16;
            let cy = (sy + (ey - sy) * eased).round().clamp(0.0, 65535.0) as u16;
            self.last_contact = Some((cx, cy));
            self.hid
                .send_touchscreen(TOUCHSCREEN_STATE_CONTACT, cx, cy, None)
                .await
                .map_err(|e| format!("swipe step {i} failed: {e}"))?;
            if i < steps {
                tokio::time::sleep(Duration::from_millis(step_ms)).await;
            }
        }
        // Brief settle hold before lifting finger.
        tokio::time::sleep(Duration::from_millis(80)).await;
        let (lx, ly) = self.last_contact.unwrap_or((ex as u16, ey as u16));
        let res = self
            .hid
            .send_touchscreen(TOUCHSCREEN_STATE_RELEASE, lx, ly, None)
            .await
            .map_err(|e| format!("swipe release failed: {e}"));
        self.last_contact = None;
        res
    }

    pub async fn type_text(&mut self, text: &str, submit_return: bool) -> Result<(), String> {
        if text.is_empty() || text.len() > 500 {
            return Err("text length must be 1..=500 bytes".into());
        }

        if can_type_direct_ascii(text) {
            if let Some(indigo) = self.indigo.as_mut() {
                for b in text.bytes() {
                    if let Some((usage, shift)) = direct_ascii_keycode(b) {
                        if shift {
                            indigo
                                .send_keyboard(0xe1, ButtonState::Down)
                                .await
                                .map_err(|e| format!("shift down failed: {e}"))?;
                        }
                        indigo
                            .send_keyboard(usage, ButtonState::Down)
                            .await
                            .map_err(|e| format!("key down failed: {e}"))?;
                        indigo
                            .send_keyboard(usage, ButtonState::Up)
                            .await
                            .map_err(|e| format!("key up failed: {e}"))?;
                        if shift {
                            let _ = indigo.send_keyboard(0xe1, ButtonState::Up).await;
                        }
                        tokio::time::sleep(Duration::from_millis(12)).await;
                    }
                }
                if submit_return {
                    indigo
                        .send_keyboard(0x28, ButtonState::Down)
                        .await
                        .map_err(|e| format!("return down failed: {e}"))?;
                    indigo
                        .send_keyboard(0x28, ButtonState::Up)
                        .await
                        .map_err(|e| format!("return up failed: {e}"))?;
                }
                return Ok(());
            }
        }

        // Fallback for Unicode, punctuation, or long text: Pasteboard + virtual keyboard Cmd+V.
        let mut paste: PasteboardServiceClient<Wire> =
            tokio::time::timeout(IO_TIMEOUT, self.rsd.connect(&mut self.adapter))
                .await
                .map_err(|_| "Pasteboard connect timed out".to_string())?
                .map_err(|e| format!("Pasteboard service unavailable: {e}"))?;
        paste
            .set_text(text, "com.apple.UIKit.pboard.general")
            .await
            .map_err(|e| format!("Pasteboard set_text failed: {e}"))?;

        self.send_virtual_keys(&[0xe3, 0x19]).await?;
        if submit_return {
            tokio::time::sleep(Duration::from_millis(40)).await;
            self.send_virtual_keys(&[0x28]).await?;
        }
        Ok(())
    }

    pub async fn press_home(&mut self) -> Result<(), String> {
        if self.indigo.is_none() {
            let client: IndigoHidClient<Wire> =
                tokio::time::timeout(IO_TIMEOUT, self.rsd.connect(&mut self.adapter))
                    .await
                    .map_err(|_| "IndigoHid connect timed out".to_string())?
                    .map_err(|e| format!("IndigoHid unavailable: {e}"))?;
            self.indigo = Some(client);
        }
        let indigo = self.indigo.as_mut().unwrap();
        indigo
            .send_button(0x0c, 0x40, ButtonState::Down)
            .await
            .map_err(|e| format!("home down failed: {e}"))?;
        tokio::time::sleep(Duration::from_millis(40)).await;
        indigo
            .send_button(0x0c, 0x40, ButtonState::Up)
            .await
            .map_err(|e| format!("home up failed: {e}"))?;
        Ok(())
    }

    pub async fn release_all(&mut self) {
        if let Some((x, y)) = self.last_contact.take() {
            let _ = tokio::time::timeout(
                Duration::from_millis(500),
                self.hid.send_touchscreen(TOUCHSCREEN_STATE_RELEASE, x, y, None),
            )
            .await;
        }
        if let Some(indigo) = self.indigo.as_mut() {
            let _ = tokio::time::timeout(
                Duration::from_millis(300),
                indigo.send_keyboard(0xe1, ButtonState::Up),
            )
            .await;
        }
    }

    async fn send_virtual_keys(&mut self, codes: &[u16]) -> Result<(), String> {
        let mut kb_client: UniversalHidServiceClient<Wire> =
            tokio::time::timeout(IO_TIMEOUT, self.rsd.connect(&mut self.adapter))
                .await
                .map_err(|_| "Virtual keyboard connect timed out".to_string())?
                .map_err(|e| format!("Virtual keyboard unavailable: {e}"))?;
        let mut service = tokio::time::timeout(IO_TIMEOUT, kb_client.create_main_keyboard())
            .await
            .map_err(|_| "create_main_keyboard timed out".to_string())?
            .map_err(|e| format!("create_main_keyboard failed: {e}"))?;

        let usages = codes
            .iter()
            .map(|c| KeyboardUsage::new(*c))
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("invalid keyboard usage: {e}"))?;

        let send_res = kb_client
            .set_main_keyboard_usages(&mut service, usages)
            .await
            .map_err(|e| format!("set_main_keyboard_usages failed: {e}"));
        let _ = tokio::time::timeout(
            Duration::from_millis(500),
            kb_client.remove_main_keyboard(&mut service),
        )
        .await;
        send_res
    }
}
