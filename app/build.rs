//! Finds the languages (lang/*.json: drop a file in, it is in the app), gives their strings to the pages, compiles the pages.
use std::{collections::BTreeMap, env, fs, path::PathBuf, process::Command};

fn main() {
    version();
    println!("cargo:rerun-if-changed=lang");
    println!("cargo:rerun-if-changed=ui");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let root = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    println!("cargo:rerun-if-env-changed=Q3S_BUNDLE_SHA256");
    let bundle = match env::var("Q3S_BUNDLE_SHA256") {
        Ok(id) => {
            assert!(id.len() == 64 && id.bytes().all(|c| c.is_ascii_hexdigit()));
            let os = if cfg!(windows) { "win" } else { "linux" };
            let archive = root.join(format!("../.build/app-{os}/backend.tar.gz"));
            println!("cargo:rerun-if-changed={}", archive.display());
            format!("Some(({id:?}, include_bytes!({archive:?})))")
        }
        Err(_) => "None".into(),
    };
    write_if_new(&out.join("bundle.rs"), &bundle);

    let mut langs: Vec<_> = fs::read_dir("lang")
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.extension().is_some_and(|e| e == "json"))
        .collect();
    langs.sort();
    let mut list = String::from("pub static LANGS: &[(&str, &str)] = &[\n");
    for p in &langs {
        let code = p.file_stem().unwrap().to_str().unwrap();
        let text = fs::read_to_string(p).unwrap();
        serde_json::from_str::<BTreeMap<String, String>>(&text)
            .unwrap_or_else(|e| panic!("{}: {e}", p.display()));
        list += &format!(
            "    ({code:?}, include_str!({:?})),\n",
            root.join(p).to_str().unwrap()
        );
    }
    list += "];\n";
    let en: BTreeMap<String, String> =
        serde_json::from_str(&fs::read_to_string("lang/en.json").expect("lang/en.json")).unwrap();

    // the strings the pages use become the properties of a global T, so that a wrong name does not compile
    let mut used = Vec::new();
    for e in fs::read_dir("ui").unwrap() {
        let p = e.unwrap().path();
        if p.extension().is_some_and(|e| e == "slint") {
            let text = fs::read_to_string(&p).unwrap();
            for (i, _) in text.match_indices("T.") {
                if text[..i].ends_with(|c: char| c.is_alphanumeric() || c == '-' || c == '_') {
                    continue;
                }
                let key: String = text[i + 2..]
                    .chars()
                    .take_while(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == '-')
                    .collect();
                assert!(
                    en.contains_key(&key),
                    "{}: T.{key} is not in lang/en.json",
                    p.display()
                );
                used.push(key);
            }
        }
    }
    used.sort();
    used.dedup();
    let mut global = String::from("export global T {\n");
    {
        list += "pub fn fill(t: &crate::ui::T, s: impl Fn(&str) -> String) {\n";
        for k in &used {
            list += &format!("    t.set_{}(s({k:?}).into());\n", k.replace('-', "_"));
        }
        list += "}\n";
    }
    for k in &used {
        global += &format!("    in property <string> {k}: {:?};\n", en[k]);
    }
    global += "}\n";
    let strings = out.join("strings.slint");
    write_if_new(&strings, &global);
    write_if_new(&out.join("lang.rs"), &list);

    println!("cargo:rerun-if-changed=assets/fonts");
    let config = slint_build::CompilerConfiguration::new()
        .with_library_paths([("strings".to_string(), strings)].into())
        .with_style("fluent".into());
    slint_build::compile_with_config("ui/main.slint", config).unwrap();
}

/// APP_VERSION: the `v*` tag and commit this is built from, Cargo.toml's version without them.
fn version() {
    let package = env::var("CARGO_PKG_VERSION").unwrap();
    // a source archive unpacked inside some other repository must not take that one's commit
    let ours = git(&["ls-files", "--error-unmatch", "Cargo.toml"]).is_some();
    let version = match ours {
        true => git(&["describe", "--tags", "--match", "v[0-9]*", "--dirty"]).or_else(|| {
            git(&["describe", "--always", "--dirty", "--exclude", "*"])
                .map(|commit| format!("{package} ({commit})"))
        }),
        false => None,
    };
    let profile = env::var("PROFILE").unwrap();
    println!("cargo:rustc-env=APP_VERSION={} · {profile}", version.unwrap_or(package));
    // only a release build of a clean, tagged commit downloads that release's files
    let exact = ["describe", "--tags", "--exact-match", "--match", "v[0-9]*", "--dirty"];
    if ours && profile == "release" {
        if let Some(tag) = git(&exact).filter(|tag| !tag.ends_with("-dirty")) {
            println!("cargo:rustc-env=APP_RELEASE={tag}");
        }
    }

    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=Cargo.toml");
    // the app's own files, for -dirty
    println!("cargo:rerun-if-changed=src");
    for name in ["HEAD", "index", "refs", "packed-refs"] {
        // a path that is not there would make Cargo run this every time
        if let Some(path) = git(&["rev-parse", "--git-path", name]) {
            if fs::metadata(&path).is_ok() {
                println!("cargo:rerun-if-changed={path}");
            }
        }
    }
}

fn git(args: &[&str]) -> Option<String> {
    let output = Command::new("git").args(args).output().ok()?;
    let text = String::from_utf8(output.stdout).ok()?.trim().to_string();
    (output.status.success() && !text.is_empty()).then_some(text)
}

fn write_if_new(p: &std::path::Path, s: &str) {
    if fs::read_to_string(p).ok().as_deref() != Some(s) {
        fs::write(p, s).unwrap();
    }
}
