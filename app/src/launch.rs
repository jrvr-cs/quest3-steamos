//! Hands off to this project's existing, working Quest 3 installer
//! (`quest3/installer.py`) instead of reimplementing it here. This only ever
//! launches that program as its own separate window; it does not drive its
//! steps, parse its output, or touch the headset itself. That script only
//! proceeds once its own "Back up Quest OS" step (and its own confirmations)
//! have run, and it refuses any headset that is not a Quest 3.
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

const SETTLE: Duration = Duration::from_secs(4);

const PYTHON_WINDOWS: &[&str] = &["python", "py", "python3"];
const PYTHON_OTHER: &[&str] = &["python3", "python"];

pub(crate) fn python_candidates() -> &'static [&'static str] {
    if cfg!(windows) {
        PYTHON_WINDOWS
    } else {
        PYTHON_OTHER
    }
}

/// Directories this app might be running from, in the order worth trying;
/// `quest3/installer.py` is looked for under each one.
fn search_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        dirs.push(cwd.clone());
        dirs.push(cwd.join(".."));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            dirs.push(dir.to_path_buf());
            dirs.push(dir.join(".."));
            dirs.push(dir.join("..").join(".."));
        }
    }
    // The checkout this binary was built from, as a last resort: this app
    // is not meant to run detached from its repository.
    dirs.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."));
    dirs
}

/// Pure for testing: the first `quest3/installer.py` found under `dirs`.
fn find_in(dirs: &[PathBuf], name: &str) -> Option<PathBuf> {
    dirs.iter()
        .map(|dir| dir.join("quest3").join(name))
        .find(|candidate| candidate.is_file())
}

/// A script in this repository's quest3/ folder.
pub(crate) fn find_script(name: &str) -> Option<PathBuf> {
    find_in(&search_dirs(), name)
}

/// Starts `quest3/installer.py` as its own window. Returns an error message
/// to show the user; never silently does nothing.
pub fn open_quest3_installer() -> Result<(), String> {
    let script = find_script("installer.py").ok_or_else(|| {
        "Could not find quest3/installer.py next to this app. Run it directly: python3 quest3/installer.py".to_string()
    })?;
    start(python_candidates(), &script)
}

fn start(programs: &[&str], script: &Path) -> Result<(), String> {
    let dir = script
        .parent()
        .filter(|dir| dir.is_dir())
        .unwrap_or_else(|| Path::new("."));
    let mut last_error = "no Python found".to_string();
    for program in programs {
        let child = Command::new(program)
            .arg(script)
            .current_dir(dir)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn();
        match child.and_then(stayed_open) {
            Ok(true) => return Ok(()),
            Ok(false) => last_error = format!("{program} stopped with an error"),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => last_error = format!("{program}: {error}"),
        }
    }
    Err(format!(
        "Installer did not open: {last_error}. Try in a terminal: python quest3/installer.py"
    ))
}

fn stayed_open(mut child: Child) -> std::io::Result<bool> {
    let end = Instant::now() + SETTLE;
    while Instant::now() < end {
        if let Some(status) = child.try_wait()? {
            return Ok(status.success());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_the_installer_under_the_first_matching_directory() {
        let temp = std::env::temp_dir().join(format!(
            "q3app-launch-test-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::SystemTime::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let quest3 = temp.join("quest3");
        std::fs::create_dir_all(&quest3).unwrap();
        let script = quest3.join("installer.py");
        std::fs::write(&script, "# stub").unwrap();

        let missing = temp.join("does-not-exist");
        let found = find_in(&[missing.clone(), temp.clone()], "installer.py");
        assert_eq!(found, Some(script));
        assert_eq!(find_in(&[missing], "installer.py"), None);

        std::fs::remove_dir_all(&temp).ok();
    }

    #[test]
    fn an_installer_that_stops_with_an_error_is_reported() {
        let program = std::env::current_exe().unwrap();
        let program = program.to_str().unwrap();
        let fails = Path::new("--no-such-option");
        let works = Path::new("no-test-has-this-name");
        let error = start(&[program], fails).unwrap_err();
        assert!(error.contains("stopped with an error"), "{error}");
        assert!(start(&["no-such-program-q3app"], works)
            .unwrap_err()
            .contains("no Python found"));
        assert_eq!(start(&["no-such-program-q3app", program], works), Ok(()));
    }
}
