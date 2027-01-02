//! Read-only device inventory, adapted from Quest1-SteamOS's engine/tools.rs and
//! engine/scan.rs (MIT). See NOTICE.md. Root and bootloader-lock checks each
//! run one fixed, read-only shell command.
use std::{
    ffi::OsString,
    io::{Read, Write},
    net::{SocketAddr, TcpStream},
    path::PathBuf,
    process::{Command, Stdio},
    time::{Duration, Instant},
};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Status {
    Connected,
    Unauthorized,
    Offline,
    NoPermissions,
    Other(String),
}

/// The two headset product codes this app supports.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// Upstream device code `eureka`.
    Quest3,
    /// Upstream device code `panther`.
    Quest3S,
}

impl Kind {
    pub fn title(self) -> &'static str {
        match self {
            Kind::Quest3 => "Meta Quest 3",
            Kind::Quest3S => "Meta Quest 3S",
        }
    }

    pub fn short(self) -> &'static str {
        match self {
            Kind::Quest3 => "3",
            Kind::Quest3S => "3S",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Device {
    pub serial: String,
    pub status: Status,
    pub product: String,
    pub model: String,
}

impl Device {
    /// "eureka" and "panther" are also used by phones: preserve upstream's Quest model check.
    pub fn headset(&self) -> Option<Kind> {
        if !self.model.to_ascii_lowercase().contains("quest") {
            return None;
        }
        match self.product.as_str() {
            "eureka" => Some(Kind::Quest3),
            "panther" => Some(Kind::Quest3S),
            _ => None,
        }
    }

    pub fn is_quest(&self) -> bool {
        self.headset().is_some()
    }

    pub fn ready(&self) -> bool {
        self.status == Status::Connected && self.is_quest()
    }

    pub fn title(&self) -> &str {
        match self.headset() {
            Some(headset) => headset.title(),
            None if self.model.is_empty() => "Android device",
            None => &self.model,
        }
    }

    pub fn state(&self) -> &str {
        match &self.status {
            Status::Connected if self.is_quest() => "Connected",
            Status::Connected => "Unsupported",
            Status::Unauthorized => "Authorize",
            Status::Offline => "Offline",
            Status::NoPermissions => "No access",
            Status::Other(_) => "Unavailable",
        }
    }

    pub fn suffix(&self) -> String {
        self.serial
            .chars()
            .rev()
            .take(4)
            .collect::<Vec<_>>()
            .into_iter()
            .rev()
            .collect()
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Snapshot {
    pub devices: Vec<Device>,
    pub error: Option<String>,
}

#[derive(Debug, Clone)]
pub struct Config {
    pub server: SocketAddr,
    pub launchers: Vec<PathBuf>,
}

impl Config {
    pub fn from_env(adb: Option<OsString>) -> Result<Self, String> {
        let socket = std::env::var("ADB_SERVER_SOCKET").ok();
        let address =
            std::env::var("ANDROID_ADB_SERVER_ADDRESS").unwrap_or_else(|_| "127.0.0.1".into());
        let port = std::env::var("ANDROID_ADB_SERVER_PORT").unwrap_or_else(|_| "5037".into());
        let server = parse_server(
            socket
                .as_deref()
                .unwrap_or(&format!("tcp:{address}:{port}")),
        )?;
        let adb = adb.or_else(|| std::env::var_os("Q3S_ADB"));
        let launchers = match adb {
            Some(path) => vec![PathBuf::from(path)],
            None if crate::bundle::embedded() => vec![crate::bundle::tool("adb")?],
            None if cfg!(windows) => vec![PathBuf::from("adb.exe")],
            None => vec![PathBuf::from("adb"), PathBuf::from("adb.exe")],
        };
        Ok(Self { server, launchers })
    }
}

fn parse_server(value: &str) -> Result<SocketAddr, String> {
    let value = value
        .strip_prefix("tcp:")
        .ok_or("ADB_SERVER_SOCKET must use tcp:IP:PORT")?;
    let value = value
        .strip_prefix("localhost:")
        .map(|port| format!("127.0.0.1:{port}"))
        .unwrap_or_else(|| value.to_owned());
    value.parse().map_err(|_| {
        "ADB server must be an IP address and port, for example tcp:127.0.0.1:5037".into()
    })
}

pub struct Scanner {
    config: Config,
    last_start: Option<Instant>,
    startup_error: Option<String>,
}

impl Scanner {
    pub fn new(config: Config) -> Self {
        Self {
            config,
            last_start: None,
            startup_error: None,
        }
    }

    pub fn look(&mut self) -> Snapshot {
        match query(self.config.server) {
            Ok(devices) => {
                self.startup_error = None;
                Snapshot {
                    devices,
                    error: None,
                }
            }
            Err(original) => {
                // Use an already-running server first: don't replace the user's ADB server.
                let can_start = original.starts_with("Cannot reach")
                    && self.config.server.ip().is_loopback()
                    && self
                        .last_start
                        .is_none_or(|last| last.elapsed() >= Duration::from_secs(10));
                let error = if can_start {
                    self.last_start = Some(Instant::now());
                    match self.start_server() {
                        Ok(()) => {
                            return match query(self.config.server) {
                                Ok(devices) => Snapshot {
                                    devices,
                                    error: None,
                                },
                                Err(error) => Snapshot {
                                    devices: vec![],
                                    error: Some(error),
                                },
                            };
                        }
                        Err(error) => {
                            self.startup_error = Some(error.clone());
                            error
                        }
                    }
                } else {
                    self.startup_error.clone().unwrap_or(original)
                };
                Snapshot {
                    devices: vec![],
                    error: Some(error),
                }
            }
        }
    }

    fn start_server(&self) -> Result<(), String> {
        for path in &self.config.launchers {
            let mut command = Command::new(path);
            command
                .args(["-P", &self.config.server.port().to_string(), "start-server"])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null());
            #[cfg(windows)]
            {
                use std::os::windows::process::CommandExt;
                command.creation_flags(0x08000000); // CREATE_NO_WINDOW
            }
            let mut child = match command.spawn() {
                Ok(child) => child,
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => continue,
                Err(error) => return Err(format!("Could not start ADB: {error}")),
            };
            let deadline = Instant::now() + Duration::from_secs(4);
            loop {
                match child.try_wait() {
                    Ok(Some(status)) if status.success() => return Ok(()),
                    Ok(Some(_)) => return Err(
                        "ADB could not start its server. Try running adb devices in a terminal."
                            .into(),
                    ),
                    Ok(None) if Instant::now() < deadline => {
                        std::thread::sleep(Duration::from_millis(25))
                    }
                    _ => {
                        let _ = child.kill();
                        let _ = child.wait();
                        return Err(
                            "ADB server startup timed out. Try running adb devices in a terminal."
                                .into(),
                        );
                    }
                }
            }
        }
        Err("ADB was not found. Install Android platform-tools, add adb to PATH, or start this app with --adb /path/to/adb.".into())
    }
}

fn connect(server: SocketAddr, unreachable: impl Into<String>) -> Result<TcpStream, String> {
    let stream =
        TcpStream::connect_timeout(&server, Duration::from_millis(400)).map_err(|_| unreachable.into())?;
    stream
        .set_read_timeout(Some(Duration::from_secs(2)))
        .map_err(|e| e.to_string())?;
    stream
        .set_write_timeout(Some(Duration::from_secs(2)))
        .map_err(|e| e.to_string())?;
    Ok(stream)
}

/// Same host inventory API as upstream, with long-list metadata and exact framing.
/// Long-list fields avoid running shell commands on connected devices.
pub fn query(server: SocketAddr) -> Result<Vec<Device>, String> {
    let mut stream = connect(
        server,
        format!("Cannot reach the ADB server at {server}. Run adb devices in the same environment as this app."),
    )?;
    exchange(&mut stream)
}

/// Whether `su` grants root to an ADB shell command, read with one fixed,
/// read-only `su -c id`. A missing/denied `su` looks the same as no root:
/// this only distinguishes "got uid 0" from "did not," never why.
pub fn read_root(server: SocketAddr, serial: &str) -> Result<bool, String> {
    let mut stream = connect(server, "Cannot reach the ADB server to check root access.")?;
    Ok(interpret_root(&read_shell_on(&mut stream, serial, "su -c id")?))
}

fn interpret_root(output: &str) -> bool {
    output.contains("uid=0")
}

/// Whether the bootloader is unlocked, read with one fixed, read-only
/// `getprop ro.boot.flash.locked` (`0` unlocked, `1` locked, as Meta/AOSP
/// devices report it).
pub fn read_bootloader_unlocked(server: SocketAddr, serial: &str) -> Result<bool, String> {
    let mut stream =
        connect(server, "Cannot reach the ADB server to check the bootloader lock state.")?;
    interpret_bootloader_unlocked(&read_shell_on(
        &mut stream,
        serial,
        "getprop ro.boot.flash.locked",
    )?)
}

fn interpret_bootloader_unlocked(output: &str) -> Result<bool, String> {
    match output {
        "0" => Ok(true),
        "1" => Ok(false),
        other => Err(format!(
            "The headset reported an unexpected bootloader lock value: '{other}'."
        )),
    }
}

fn service(stream: &mut (impl Read + Write), request: &str) -> Result<(), String> {
    if request.len() > 0xffff {
        return Err("Invalid ADB request length.".into());
    }
    stream
        .write_all(format!("{:04x}{request}", request.len()).as_bytes())
        .map_err(|e| e.to_string())?;
    let mut status = [0; 4];
    stream
        .read_exact(&mut status)
        .map_err(|_| "The headset did not answer the check.".to_string())?;
    match &status {
        b"OKAY" => Ok(()),
        b"FAIL" => {
            let mut size = [0; 4];
            stream
                .read_exact(&mut size)
                .map_err(|_| "Incomplete ADB error response.".to_string())?;
            let size = std::str::from_utf8(&size)
                .ok()
                .and_then(|s| usize::from_str_radix(s, 16).ok())
                .ok_or("Invalid ADB error response.")?;
            let mut body = vec![0; size];
            stream
                .read_exact(&mut body)
                .map_err(|_| "Incomplete ADB error response.".to_string())?;
            Err(format!("ADB: {}", String::from_utf8_lossy(&body).trim()))
        }
        _ => Err("Invalid ADB response.".into()),
    }
}

/// Address the selected device explicitly; do not use ADB's implicit default
/// device. Runs one fixed, read-only shell command and returns its trimmed
/// output (stdout and stderr combined, as the plain `shell:` service does).
fn read_shell_on(
    stream: &mut (impl Read + Write),
    serial: &str,
    command: &str,
) -> Result<String, String> {
    if serial.is_empty() {
        return Err("No headset was selected.".into());
    }
    service(stream, &format!("host:transport:{serial}"))?;
    service(stream, &format!("shell:{command}"))?;
    let mut output = Vec::new();
    stream
        .take(4097)
        .read_to_end(&mut output)
        .map_err(|_| "The headset's check timed out or was interrupted. Try again.".to_string())?;
    if output.len() > 4096 {
        return Err("The headset returned an oversized response.".into());
    }
    let text = std::str::from_utf8(&output).map_err(|_| "Invalid text in the response.")?;
    Ok(text.trim().to_owned())
}

fn exchange(stream: &mut (impl Read + Write)) -> Result<Vec<Device>, String> {
    let service = "host:devices-l";
    stream
        .write_all(format!("{:04x}{service}", service.len()).as_bytes())
        .map_err(|e| e.to_string())?;
    let mut status = [0; 4];
    stream
        .read_exact(&mut status)
        .map_err(|_| "ADB did not finish its response. Try Refresh.".to_string())?;
    if &status != b"OKAY" && &status != b"FAIL" {
        return Err("The ADB server returned an invalid response.".into());
    }
    let mut size = [0; 4];
    stream
        .read_exact(&mut size)
        .map_err(|_| "Incomplete ADB response length.".to_string())?;
    let size = std::str::from_utf8(&size)
        .ok()
        .and_then(|s| usize::from_str_radix(s, 16).ok())
        .ok_or("Invalid ADB response length.")?;
    let mut body = vec![0; size];
    stream
        .read_exact(&mut body)
        .map_err(|_| "Incomplete ADB device list.".to_string())?;
    let body = String::from_utf8(body).map_err(|_| "Invalid text in ADB response.")?;
    if &status == b"FAIL" {
        return Err(format!("ADB server: {}", body.trim()));
    }
    Ok(parse_devices(&body))
}

pub fn parse_devices(text: &str) -> Vec<Device> {
    // Adapted from upstream parse_devices; accept both protocol tabs and CLI spaces.
    let mut devices: Vec<_> = text
        .lines()
        .filter_map(|line| {
            let line = line.trim();
            if line.is_empty() || line.starts_with("List of devices") || line.starts_with('*') {
                return None;
            }
            let (serial, details) = line.split_once(char::is_whitespace)?;
            let details = details.trim();
            let status = if details.starts_with("no permissions") {
                Status::NoPermissions
            } else {
                match details.split_whitespace().next()? {
                    "device" => Status::Connected,
                    "unauthorized" => Status::Unauthorized,
                    "offline" => Status::Offline,
                    state => Status::Other(state.to_string()),
                }
            };
            let field = |key: &str| {
                details
                    .split_whitespace()
                    .find_map(|s| s.strip_prefix(key))
                    .unwrap_or("")
                    .to_string()
            };
            let product = match field("device:") {
                product if !product.is_empty() => product,
                _ => field("product:"),
            };
            Some(Device {
                serial: serial.into(),
                status,
                product,
                model: field("model:").replace('_', " "),
            })
        })
        .collect();
    devices.sort_by(|a, b| a.serial.cmp(&b.serial));
    devices.dedup_by(|a, b| a.serial == b.serial);
    devices
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{io::Cursor, net::IpAddr};

    #[test]
    fn states_models_and_quest_identity() {
        let devices = parse_devices(
            "List of devices attached\nA\tdevice product:panther model:Quest_3S device:panther\nB unauthorized\nC offline\nD no permissions (missing udev rules)\nE device product:panther model:Pixel_7 device:panther\nF sideload\nG\tdevice product:eureka model:Quest_3 device:eureka\n",
        );
        assert_eq!(devices.len(), 7);
        assert!(devices[0].ready());
        assert_eq!(devices[0].headset(), Some(Kind::Quest3S));
        assert_eq!(devices[1].status, Status::Unauthorized);
        assert_eq!(devices[2].status, Status::Offline);
        assert_eq!(devices[3].status, Status::NoPermissions);
        assert!(!devices[4].is_quest());
        assert!(!devices[5].ready());
        assert!(devices[6].ready());
        assert_eq!(devices[6].headset(), Some(Kind::Quest3));
        assert_eq!(devices[6].title(), "Meta Quest 3");
    }

    struct Wire {
        input: Cursor<Vec<u8>>,
        output: Vec<u8>,
    }

    impl Wire {
        fn new(text: &str) -> Self {
            Self {
                input: Cursor::new(text.as_bytes().to_vec()),
                output: vec![],
            }
        }
    }

    impl Read for Wire {
        fn read(&mut self, bytes: &mut [u8]) -> std::io::Result<usize> {
            // Force a fragmented response, including its four-byte headers.
            let count = bytes.len().min(1);
            self.input.read(&mut bytes[..count])
        }
    }

    impl Write for Wire {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            self.output.extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn reads_fragmented_protocol_without_waiting_for_eof() {
        let body = "demo\tdevice product:panther model:Quest_3S device:panther\n";
        let response = format!("OKAY{:04x}{body}", body.len());
        let mut wire = Wire::new(&(response.clone() + "extra bytes that must not be consumed"));
        assert!(exchange(&mut wire).unwrap()[0].ready());
        assert_eq!(wire.output, b"000ehost:devices-l");
        assert_eq!(wire.input.position(), response.len() as u64);
        assert!(exchange(&mut Wire::new("OKAY0000")).unwrap().is_empty());
    }

    #[test]
    fn reports_server_failure_and_incomplete_responses() {
        assert_eq!(
            exchange(&mut Wire::new("FAIL0004busy")).unwrap_err(),
            "ADB server: busy"
        );
        for reply in ["BAD!", "OKAYzzzz", "OKAY0008abc", "OKAY00"] {
            assert!(exchange(&mut Wire::new(reply)).is_err());
        }
        assert_eq!(
            parse_server("tcp:localhost:5037").unwrap().ip(),
            IpAddr::from([127, 0, 0, 1])
        );
    }

    #[test]
    fn shell_check_targets_one_device_with_the_exact_fixed_command() {
        let mut wire = Wire::new("OKAYOKAYuid=0(root) gid=0(root)\n");
        assert_eq!(
            read_shell_on(&mut wire, "demo-a", "su -c id").unwrap(),
            "uid=0(root) gid=0(root)"
        );
        let transport = "host:transport:demo-a";
        let command = "shell:su -c id";
        assert_eq!(
            wire.output,
            format!(
                "{:04x}{transport}{:04x}{command}",
                transport.len(),
                command.len()
            )
            .as_bytes()
        );
        for reply in ["OKAYOKAY", "FAIL0004gone"] {
            let result = read_shell_on(&mut Wire::new(reply), "demo-a", "su -c id");
            if reply.starts_with("FAIL") {
                assert!(result.is_err());
            } else {
                // An empty, successful response is valid output (e.g. "su" ran but printed nothing).
                assert_eq!(result.unwrap(), "");
            }
        }
        assert!(read_shell_on(&mut Wire::new("OKAYOKAY"), "", "su -c id").is_err());
    }

    #[test]
    fn root_and_bootloader_results_are_interpreted_from_exact_output() {
        assert!(interpret_root("uid=0(root) gid=0(root) groups=0(root)"));
        assert!(!interpret_root("/system/bin/sh: su: not found"));
        assert!(!interpret_root(""));
        assert_eq!(interpret_bootloader_unlocked("0"), Ok(true));
        assert_eq!(interpret_bootloader_unlocked("1"), Ok(false));
        assert!(interpret_bootloader_unlocked("").is_err());
        assert!(interpret_bootloader_unlocked("2").is_err());
    }
}
