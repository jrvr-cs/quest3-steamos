//! One backend process per operation. Only the worker reads its protocol or waits for exit.
use serde_json::{Value, json};
use std::{
    env,
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    process::{ChildStdin, Command, Stdio},
    sync::mpsc::Sender,
};

use crate::install::Operation;

pub struct Request {
    pub operation: Operation,
    pub model: &'static str,
    pub serial: String,
    pub destination: String,
    pub adb: Option<PathBuf>,
}

fn backend() -> Result<Command, String> {
    if crate::bundle::embedded() {
        return Ok(Command::new(crate::bundle::helper()?));
    }
    let exe = env::current_exe().map_err(|e| e.to_string())?;
    let helper = exe
        .with_file_name("backend")
        .join(format!("quest3-backend{}", env::consts::EXE_SUFFIX));
    if helper.is_file() {
        return Ok(Command::new(helper));
    }
    // A developer can point at an independently built helper. Never search the working directory.
    if option_env!("APP_RELEASE").is_none() {
        if let Some(path) = env::var_os("Q3S_BACKEND") {
            let path = PathBuf::from(path);
            if !path.is_absolute() || !path.is_file() {
                return Err(
                    "Q3S_BACKEND must point to an absolute backend executable path.".into(),
                );
            }
            return Ok(Command::new(path));
        }
        #[cfg(debug_assertions)]
        {
            let script = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../quest3/backend.py");
            if script.is_file() {
                let mut cmd = Command::new(if cfg!(windows) { "python" } else { "python3" });
                cmd.arg(script);
                return Ok(cmd);
            }
        }
    }
    Err("The installer helper is missing. Install a complete app package.".into())
}

/// Validate the actual packaged interpreter, tools, resources and wire protocol offline.
pub fn check_bundle() -> Result<(), String> {
    let output = Command::new(crate::bundle::helper()?)
        .arg("--check-bundle")
        .env_remove("Q3S_ADB")
        .stderr(Stdio::inherit())
        .output()
        .map_err(|e| e.to_string())?;
    if !output.status.success() {
        return Err(format!("Bundle check failed ({})", output.status));
    }
    for model in ["Quest3", "Quest3S"] {
        let request = Request {
            operation: Operation::Capabilities,
            model,
            serial: String::new(),
            destination: String::new(),
            adb: None,
        };
        let (tx, _rx) = std::sync::mpsc::channel();
        if !read_events(&output.stdout[..], &request, &tx)? {
            return Err("Bundle check cancelled.".into());
        }
    }
    Ok(())
}

impl Request {
    fn command(&self) -> Result<Command, String> {
        let mut cmd = backend()?;
        cmd.arg(self.operation.name());
        if self.operation != Operation::Capabilities {
            cmd.args(["--model", self.model]);
        }
        match self.operation {
            Operation::Download => {
                let release = option_env!("APP_RELEASE").ok_or("This build has no release tag.")?;
                cmd.args(["--release", release]);
            }
            Operation::Backup => {
                if !std::path::Path::new(&self.destination).is_absolute() {
                    return Err("Enter a full path for the backup folder.".into());
                }
                cmd.args(["--destination", &self.destination]);
            }
            _ => {}
        }
        cmd.env("Q3S_SELECTED_SERIAL", &self.serial)
            .env("Q3S_BACKEND_CONTROL", "1");
        if let Some(path) = &self.adb {
            cmd.env("Q3S_ADB", path);
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        Ok(cmd)
    }
}

pub enum Event {
    Input(ChildStdin),
    Capabilities(Vec<String>),
    Message(String),
    Progress(u64, u64),
    Confirm(u64, String),
    Running,
    Finished(Result<bool, String>), // true on success, false when cancelled
}

pub fn answer(input: &mut ChildStdin, response: Option<(u64, bool)>) -> std::io::Result<()> {
    let value = match response {
        Some((id, accepted)) => json!({"event":"confirm", "id":id, "accepted":accepted}),
        None => json!({"event":"cancel"}),
    };
    writeln!(input, "{value}")?;
    input.flush()
}

fn read_events(
    reader: impl BufRead,
    request: &Request,
    tx: &Sender<Event>,
) -> Result<bool, String> {
    let mut started = false;
    let mut caps = false;
    let mut terminal = None;
    let mut prompt = 0;
    let operation = request.operation;
    let send = |event| {
        tx.send(event)
            .map_err(|_| "The app disconnected.".to_string())
    };
    let invalid = "Invalid response from the installer helper.";
    for line in reader.lines() {
        let data: Value =
            serde_json::from_str(&line.map_err(|e| e.to_string())?).map_err(|_| invalid)?;
        let field = |key: &str| data[key].as_str().filter(|s| !s.is_empty()).ok_or(invalid);
        let event = field("event")?;
        if data["protocol"] != 1
            || terminal.is_some()
            || (!started && event != "started" && event != "error")
        {
            return Err(invalid.into());
        }
        match event {
            "started"
                if !started
                    && field("command")? == operation.name()
                    && (operation == Operation::Capabilities
                        || field("model")? == request.model) =>
            {
                started = true
            }
            "capabilities" if operation == Operation::Capabilities && !caps => {
                let model = &data["models"][request.model];
                let product = if request.model == "Quest3S" {
                    "panther"
                } else {
                    "eureka"
                };
                if model["device"] != product {
                    return Err(invalid.into());
                }
                let commands = model["commands"]
                    .as_array()
                    .ok_or(invalid)?
                    .iter()
                    .map(|v| v.as_str().map(str::to_owned).ok_or(invalid))
                    .collect::<Result<_, _>>()?;
                send(Event::Capabilities(commands))?;
                caps = true;
            }
            "step" => send(Event::Message(format!(
                "{} · {}",
                field("step")?,
                field("status")?
            )))?,
            "message" => send(Event::Message(field("message")?.into()))?,
            "progress" => send(Event::Progress(
                data["completed"].as_u64().ok_or(invalid)?,
                data["total"].as_u64().ok_or(invalid)?,
            ))?,
            "confirmation" if matches!(operation, Operation::Backup | Operation::Boot) => {
                prompt += 1;
                if data["id"].as_u64() != Some(prompt) {
                    return Err(invalid.into());
                }
                send(Event::Confirm(prompt, field("message")?.into()))?;
            }
            "running" if operation == Operation::Boot => send(Event::Running)?,
            "complete"
                if field("command")? == operation.name()
                    && (operation != Operation::Capabilities || caps) =>
            {
                terminal = Some(true)
            }
            "cancelled" if field("command")? == operation.name() => terminal = Some(false),
            "error" => return Err(field("message")?.into()),
            _ => return Err(invalid.into()),
        }
    }
    terminal.ok_or_else(|| "The installer helper exited without a final response.".into())
}

fn run(mut command: Command, request: &Request, tx: &Sender<Event>) -> Result<bool, String> {
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|e| format!("Could not start the installer helper. {e}"))?;
    let result = if tx.send(Event::Input(child.stdin.take().unwrap())).is_ok() {
        read_events(BufReader::new(child.stdout.take().unwrap()), request, tx)
    } else {
        Err("The app disconnected.".into())
    };
    if result.is_err() {
        let _ = child.kill();
    }
    let status = child.wait().map_err(|e| e.to_string())?;
    let completed = result?;
    if completed && !status.success() {
        return Err(format!("The installer helper failed ({status})."));
    }
    Ok(completed)
}

pub fn start(request: Request, tx: Sender<Event>) {
    std::thread::spawn(move || {
        let result = request.command().and_then(|cmd| run(cmd, &request, &tx));
        let _ = tx.send(Event::Finished(result));
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{sync::mpsc, time::Duration};

    fn request(operation: Operation) -> Request {
        Request {
            operation,
            model: "Quest3",
            serial: "demo".into(),
            destination: String::new(),
            adb: None,
        }
    }

    #[test]
    fn wrong_protocol_model_and_truncated_output_cannot_succeed() {
        let (tx, _rx) = mpsc::channel();
        let start = r#"{"protocol":1,"event":"started","command":"boot","model":"Quest3"}"#;
        let end = r#"{"protocol":1,"event":"complete","command":"boot"}"#;
        for stream in [
            format!("{start}\n{end}\n{end}"),
            format!("{}\n{end}", start.replace("Quest3", "Quest3S")),
            format!("{}\n{end}", start.replace(":1", ":2")),
            format!("{start}\nnot json"),
            start.to_string(),
            end.to_string(),
        ] {
            assert!(read_events(stream.as_bytes(), &request(Operation::Boot), &tx).is_err());
        }
    }

    #[test]
    fn confirmation_and_cancellation_cross_real_pipes() {
        // Run the real Python entry point with a simulated RAM session and no device imports.
        let mut cmd = Command::new(if cfg!(windows) { "python" } else { "python3" });
        cmd.env("Q3S_BACKEND_CONTROL", "1")
            .arg("-B")
            .arg("-c")
            .arg(
                r#"
import sys, types, threading
sys.path.insert(0, sys.argv[1])
import backend
class Stopped(Exception): pass
def start(phone):
    if not phone.confirm("Start session?"):
        raise Stopped
    ended = threading.Event()
    phone.running(types.SimpleNamespace(shutdown=ended.set))
    if not ended.wait(5):
        raise RuntimeError("No stop request")
setup = types.SimpleNamespace(headset=None, start=start, missing=lambda: [],
                              valve=types.SimpleNamespace(Stopped=Stopped))
sys.exit(backend.main(["boot", "--model", "Quest3"], load=lambda name: setup))
"#,
            )
            .arg(concat!(env!("CARGO_MANIFEST_DIR"), "/../quest3"));
        let (tx, rx) = mpsc::channel();
        let worker = std::thread::spawn(move || run(cmd, &request(Operation::Boot), &tx));
        let receive = || rx.recv_timeout(Duration::from_secs(10)).unwrap();
        let Event::Input(mut input) = receive() else {
            panic!("input missing")
        };
        let Event::Confirm(id, text) = receive() else {
            panic!("confirmation missing")
        };
        assert_eq!(text, "Start session?");
        answer(&mut input, Some((id, true))).unwrap();
        assert!(matches!(receive(), Event::Running));
        answer(&mut input, None).unwrap();
        assert_eq!(worker.join().unwrap(), Ok(false));
    }
}
