#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
use q3app::{
    adb, connection,
    gui::{self, PAGES},
};
use slint::ComponentHandle;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut page = "welcome".to_string();
    let mut theme = "system".to_string();
    let mut still = false;
    let mut preview = false;
    let mut check_adb = false;
    let mut adb_path = None;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--check-bundle" => {
                q3app::launch::check_bundle()?;
                println!("Bundled backend and Android tools passed.");
                return Ok(());
            }
            "--check-adb" => check_adb = true,
            "--preview" => preview = true,
            "--adb" => adb_path = Some(args.next().ok_or("--adb needs the path to adb")?.into()),
            "--page" => page = args.next().ok_or("--page needs a page name")?,
            "--theme" => theme = args.next().ok_or("--theme needs system, dark, or light")?,
            "--reduced-motion" => still = true,
            "--list-pages" => {
                for (name, _) in PAGES {
                    println!("{name}");
                }
                return Ok(());
            }
            "--help" | "-h" => {
                println!(
                    "Quest3-SteamOS setup\n\n--adb PATH              ADB executable (otherwise Q3S_ADB, bundled adb or PATH)\n--preview               Sample-data UI gallery, without ADB polling\n--check-bundle          Test packaged tools and backend offline\n--check-adb             Check detection once, without opening a window\n--page NAME\n--theme system|dark|light\n--reduced-motion\n--list-pages\n\nDefault: live ADB device detection for a Quest 3 or Quest 3S. Continue through device checks to open setup."
                );
                return Ok(());
            }
            _ => return Err(format!("Unknown option: {arg}").into()),
        }
    }
    if check_adb {
        let snapshot = adb::Scanner::new(adb::Config::from_env(adb_path)?).look();
        if let Some(error) = snapshot.error {
            return Err(error.into());
        }
        println!(
            "ADB devices: {}; Quest 3/3S ready: {}",
            snapshot.devices.len(),
            snapshot.devices.iter().filter(|d| d.ready()).count()
        );
        for device in &snapshot.devices {
            println!("{}: {}", device.title(), device.state());
        }
        return Ok(());
    }
    let initial = PAGES
        .iter()
        .find(|(name, _)| *name == page)
        .ok_or("Unknown page; use --list-pages")?
        .1;
    let look = match theme.as_str() {
        "system" => 0,
        "dark" => 1,
        "light" => 2,
        _ => return Err("Unknown theme; use system, dark, or light".into()),
    };
    if !preview && !connection::allowed_page(initial) {
        return Err("Open setup through device checks, or use --preview for sample pages.".into());
    }
    let ui = gui::create(initial)?;
    gui::set_look(&ui, look);
    ui.global::<q3app::ui::Theme>().set_still(still);
    let _monitor = if preview {
        None
    } else {
        Some(connection::start(&ui, adb::Config::from_env(adb_path)?))
    };
    ui.run()?;
    Ok(())
}
