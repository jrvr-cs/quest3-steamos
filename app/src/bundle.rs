//! The build script embeds a compressed backend. Publish it atomically so two
//! launches (or an update during a RAM session) cannot mix runtime versions.
use flate2::read::GzDecoder;
use std::{
    env, fs, io,
    path::{Path, PathBuf},
};

const BUNDLE: Option<(&str, &[u8])> = include!(concat!(env!("OUT_DIR"), "/bundle.rs"));

pub fn embedded() -> bool {
    BUNDLE.is_some()
}

fn cache() -> Result<PathBuf, String> {
    #[cfg(windows)]
    let base = env::var_os("LOCALAPPDATA").map(PathBuf::from);
    #[cfg(not(windows))]
    let base = env::var_os("XDG_CACHE_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| env::home_dir().map(|home| home.join(".cache")));
    base.filter(|path| path.is_absolute())
        .map(|path| path.join("quest3-steamos/runtime"))
        .ok_or_else(|| "Cannot find the user cache directory.".to_string())
}

fn unpack(target: &Path, bytes: &[u8]) -> io::Result<()> {
    if target.is_dir() {
        return Ok(());
    }
    let parent = target.parent().unwrap();
    fs::create_dir_all(parent)?;
    let temp = tempfile::tempdir_in(parent)?;
    let mut archive = tar::Archive::new(GzDecoder::new(bytes));
    archive.set_preserve_mtime(false);
    archive.unpack(temp.path())?;
    match fs::rename(temp.path(), target) {
        Err(_) if target.is_dir() => Ok(()), // another instance finished first
        result => result,
    }
}

fn executable(relative: &str) -> Result<PathBuf, String> {
    let (id, bytes) = BUNDLE.ok_or("This executable was built without a backend bundle.")?;
    let dir = cache()?.join(id);
    unpack(&dir, bytes).map_err(|e| format!("Cannot unpack {}: {e}", dir.display()))?;
    let path = dir.join(format!("{relative}{}", env::consts::EXE_SUFFIX));
    if !path.is_file() {
        return Err(format!(
            "Incomplete runtime. Remove {} and reopen the app.",
            dir.display()
        ));
    }
    Ok(path)
}

pub fn helper() -> Result<PathBuf, String> {
    executable("quest3-backend")
}

pub fn tool(name: &str) -> Result<PathBuf, String> {
    executable(&format!("platform-tools/{name}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{Compression, write::GzEncoder};

    #[test]
    fn publishes_a_complete_runtime_once() {
        let root = tempfile::tempdir().unwrap();
        let dir = root.path().join("runtime/id");
        assert!(unpack(&dir, b"broken archive").is_err());
        assert!(!dir.exists());

        let mut archive = tar::Builder::new(GzEncoder::new(Vec::new(), Compression::fast()));
        let mut header = tar::Header::new_gnu();
        header.set_size(3);
        header.set_mode(0o755);
        archive
            .append_data(&mut header, "platform-tools/adb", &b"adb"[..])
            .unwrap();
        let bytes = archive.into_inner().unwrap().finish().unwrap();
        unpack(&dir, &bytes).unwrap();
        assert_eq!(fs::read(dir.join("platform-tools/adb")).unwrap(), b"adb");
        // A second launch reuses the existing runtime without extracting again.
        unpack(&dir, b"unused").unwrap();
    }
}
