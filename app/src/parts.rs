//! In a release build of a tagged commit, downloads that release's files for
//! the connected headset with `quest3/download_parts.py`, which checks them.
//! Any other build downloads nothing, so self-built files stay as they are.
use crate::{launch, ui::App, ui::Main};
use slint::{ComponentHandle, Weak};
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};

static BUSY: AtomicBool = AtomicBool::new(false);

pub fn busy() -> bool {
    BUSY.load(Ordering::SeqCst)
}

fn headset(model: &str) -> Option<&'static str> {
    match model {
        "3" => Some("Quest3"),
        "3S" => Some("Quest3S"),
        _ => None,
    }
}

fn run(headset: &str, release: &str) -> Result<(), String> {
    let script = launch::find_script("download_parts.py")
        .ok_or("Could not find quest3/download_parts.py next to this app.")?;
    let mut last_error = "no Python found".to_string();
    for program in launch::python_candidates() {
        match Command::new(program)
            .arg(&script)
            .args([headset, release])
            .output()
        {
            Ok(output) if output.status.success() => return Ok(()),
            Ok(output) => {
                let text = String::from_utf8_lossy(&output.stderr);
                let line = text.trim().lines().last().unwrap_or("").to_string();
                if line.starts_with("download failed") {
                    return Err(line);
                }
                last_error = format!("{program} stopped with an error");
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => last_error = format!("{program}: {error}"),
        }
    }
    Err(format!("download failed: {last_error}"))
}

/// Starts the download in the background, if this build has a release.
pub fn fetch(ui: &Main) {
    let Some(release) = option_env!("APP_RELEASE") else {
        return;
    };
    let app = ui.global::<App>();
    let Some(headset) = headset(&app.get_model()) else {
        return;
    };
    if BUSY.swap(true, Ordering::SeqCst) {
        return;
    }
    app.set_flash(format!("Downloading the {release} files for the {headset} ...").into());
    let weak: Weak<Main> = ui.as_weak();
    std::thread::spawn(move || {
        let result = run(headset, release);
        BUSY.store(false, Ordering::SeqCst);
        let _ = weak.upgrade_in_event_loop(move |ui| {
            let text = match result {
                Ok(()) => format!("The {release} files for the {headset} are ready."),
                Err(error) => error,
            };
            ui.global::<App>().set_flash(text.into());
        });
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_two_headsets_have_files() {
        assert_eq!(headset("3"), Some("Quest3"));
        assert_eq!(headset("3S"), Some("Quest3S"));
        assert_eq!(headset(""), None);
    }
}
