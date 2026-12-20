//! Owner-initiated iOS 27 on-device RemotePairing responder (`_remotepairing-pairable-host._tcp`).
//! Same-device IP check ensures no remote LAN device can claim the pairing listener.

use std::net::{IpAddr, Ipv4Addr};
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::time::{Duration, Instant};

use base64::Engine;
use serde::Serialize;

use crate::transport::{PairableHostInfo, RpPairingFile, accept_pairing};

pub enum PairEvent {
    Connected,
    Code(String),
    Paired { plist_b64: String, peer_id: String },
    Failed(String),
}

#[derive(Debug, Serialize)]
pub struct PairStartInfo {
    pub ok: bool,
    pub identifier: String,
    pub port: u16,
    pub txt: Vec<(String, String)>,
}

#[derive(Debug, Serialize)]
pub struct PairPollResponse {
    pub state: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pin: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pairing_plist_b64: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub peer_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

pub struct ActivePairing {
    updates: Receiver<PairEvent>,
    expires: Instant,
    last_pin: Option<String>,
    connected: bool,
    _runtime: tokio::runtime::Runtime,
}

fn same_device(local: IpAddr, remote: IpAddr) -> bool {
    local == remote || (local.is_loopback() && remote.is_loopback())
}

impl ActivePairing {
    pub fn start(host_name: &str) -> Result<(Self, PairStartInfo), String> {
        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(1)
            .thread_stack_size(4 * 1024 * 1024)
            .enable_all()
            .build()
            .map_err(|e| format!("pairing runtime init failed: {e}"))?;

        let listener = runtime
            .block_on(tokio::net::TcpListener::bind((Ipv4Addr::UNSPECIFIED, 0)))
            .map_err(|e| format!("pairing listener bind failed: {e}"))?;
        let port = listener
            .local_addr()
            .map_err(|e| format!("pairing listener address failed: {e}"))?
            .port();

        let mut record = RpPairingFile::generate(&uuid::Uuid::new_v4().to_string());
        let identifier = record.identifier.clone();
        let display_name = if host_name.trim().is_empty() {
            format!("Moot {}", identifier[..4].to_ascii_uppercase())
        } else {
            host_name.trim().to_string()
        };
        let info = PairableHostInfo::generate(display_name, "Mac17,7".into());
        let txt = info.mdns_txt_records(&identifier);
        let (tx, updates) = mpsc::channel();
        let tx_timeout = tx.clone();

        runtime.spawn(async move {
            let attempt = async move {
                let stream = loop {
                    let (stream, peer) = match listener.accept().await {
                        Ok(pair) => pair,
                        Err(e) => {
                            let _ = tx.send(PairEvent::Failed(format!("accept failed: {e}")));
                            return;
                        }
                    };
                    let Ok(local_addr) = stream.local_addr() else {
                        continue;
                    };
                    if same_device(local_addr.ip(), peer.ip())
                        && matches!(
                            tokio::time::timeout(Duration::from_secs(5), stream.peek(&mut [0]))
                                .await,
                            Ok(Ok(1))
                        )
                    {
                        break stream;
                    }
                };
                drop(listener);
                let _ = tx.send(PairEvent::Connected);
                let result = accept_pairing(
                    stream,
                    info,
                    &mut record,
                    || {},
                    |pin| {
                        let _ = tx.send(PairEvent::Code(pin));
                    },
                )
                .await;
                match result {
                    Ok(()) => {
                        if let Some(peer) = record.peer_identity.as_ref() {
                            let peer_id = String::from_utf8_lossy(&peer.identifier).into_owned();
                            let plist_b64 = base64::engine::general_purpose::STANDARD
                                .encode(record.to_bytes());
                            let _ = tx.send(PairEvent::Paired { plist_b64, peer_id });
                        } else {
                            let _ = tx.send(PairEvent::Failed(
                                "pairing finished without verified device identity".into(),
                            ));
                        }
                    }
                    Err(e) => {
                        let _ = tx.send(PairEvent::Failed(format!("pairing handshake failed: {e}")));
                    }
                }
            };
            if tokio::time::timeout(Duration::from_secs(90), attempt)
                .await
                .is_err()
            {
                let _ = tx_timeout.send(PairEvent::Failed("pairing timed out after 90s".into()));
            }
        });

        let start_info = PairStartInfo {
            ok: true,
            identifier,
            port,
            txt,
        };
        Ok((
            Self {
                updates,
                expires: Instant::now() + Duration::from_secs(90),
                last_pin: None,
                connected: false,
                _runtime: runtime,
            },
            start_info,
        ))
    }

    pub fn poll(&mut self) -> (PairPollResponse, bool) {
        loop {
            match self.updates.try_recv() {
                Ok(PairEvent::Connected) => {
                    self.connected = true;
                }
                Ok(PairEvent::Code(pin)) => {
                    self.last_pin = Some(pin);
                }
                Ok(PairEvent::Paired { plist_b64, peer_id }) => {
                    return (
                        PairPollResponse {
                            state: "paired",
                            pin: None,
                            pairing_plist_b64: Some(plist_b64),
                            peer_id: Some(peer_id),
                            error: None,
                        },
                        true,
                    );
                }
                Ok(PairEvent::Failed(err)) => {
                    return (
                        PairPollResponse {
                            state: "failed",
                            pin: None,
                            pairing_plist_b64: None,
                            peer_id: None,
                            error: Some(err),
                        },
                        true,
                    );
                }
                Err(TryRecvError::Empty) => {
                    if Instant::now() >= self.expires {
                        return (
                            PairPollResponse {
                                state: "failed",
                                pin: None,
                                pairing_plist_b64: None,
                                peer_id: None,
                                error: Some("pairing expired".into()),
                            },
                            true,
                        );
                    }
                    if let Some(pin) = self.last_pin.clone() {
                        return (
                            PairPollResponse {
                                state: "code",
                                pin: Some(pin),
                                pairing_plist_b64: None,
                                peer_id: None,
                                error: None,
                            },
                            false,
                        );
                    }
                    return (
                        PairPollResponse {
                            state: if self.connected { "connected" } else { "waiting" },
                            pin: None,
                            pairing_plist_b64: None,
                            peer_id: None,
                            error: None,
                        },
                        false,
                    );
                }
                Err(TryRecvError::Disconnected) => {
                    return (
                        PairPollResponse {
                            state: "failed",
                            pin: None,
                            pairing_plist_b64: None,
                            peer_id: None,
                            error: Some("pairing worker exited".into()),
                        },
                        true,
                    );
                }
            }
        }
    }
}
