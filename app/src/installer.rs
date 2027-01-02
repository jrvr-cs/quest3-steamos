use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

const SETTLE: Duration = Duration::from_secs(4);

const PYTHON_WINDOWS: &[&str] = &["python", "py", "python3"];
const PYTHON_OTHER: &[&str] = &["python3", "python"];

fn python_candidates() -> &'static [&'static str] {
    if cfg!(windows) {
        PYTHON_WINDOWS
    } else {
        PYTHON_OTHER
    }
}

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
    dirs.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."));
    dirs
}

fn find_installer_in(dirs: &[PathBuf]) -> Option<PathBuf> {
    dirs.iter()
        .map(|dir| dir.join("quest3").join("installer.py"))
        .find(|candidate| candidate.is_file())
}

fn find_program_in(dir: &Path) -> Option<PathBuf> {
    let program = dir.join("Quest3-SteamOS.exe");
    (cfg!(windows) && program.is_file()).then_some(program)
}

pub fn open() -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|error| error.to_string())?;
    if let Some(program) = exe.parent().and_then(find_program_in) {
        return Command::new(&program)
            .spawn()
            .and_then(stayed_open)
            .map_err(|error| error.to_string())
            .and_then(|open| {
                open.then_some(())
                    .ok_or_else(|| "Quest3-SteamOS.exe stopped with an error.".to_string())
            });
    }
    let script = find_installer_in(&search_dirs()).ok_or_else(|| {
        "The installer is not here. Put Quest3-SteamOS.exe in the same folder as this app and try again.".to_string()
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
            "q3app-installer-test-{}-{}",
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
        let found = find_installer_in(&[missing.clone(), temp.clone()]);
        assert_eq!(found, Some(script));
        assert_eq!(find_installer_in(&[missing]), None);

        assert_eq!(find_program_in(&temp), None);
        let program = temp.join("Quest3-SteamOS.exe");
        std::fs::write(&program, "stub").unwrap();
        assert_eq!(find_program_in(&temp), cfg!(windows).then_some(program));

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
