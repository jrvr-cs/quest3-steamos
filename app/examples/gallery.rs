//! Render every real view without a display server or a connected headset.
use q3app::{
    adb, connection, gui,
    ui::{App, Look, Page, Theme},
};
use slint::ComponentHandle;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let output = std::path::PathBuf::from(args.next().unwrap_or_else(|| "dist/gallery".into()));
    let width: u32 = args.next().unwrap_or_else(|| "1280".into()).parse()?;
    let height: u32 = args.next().unwrap_or_else(|| "800".into()).parse()?;
    std::fs::create_dir_all(&output)?;
    slint::platform::set_platform(Box::new(i_slint_backend_testing::TestingBackend::new(
        i_slint_backend_testing::TestingBackendOptions {
            mock_time: true,
            renderer_name: Some("software".into()),
            ..Default::default()
        },
    )))?;
    let ui = gui::create(gui::PAGES[0].1)?;
    ui.window()
        .set_size(slint::PhysicalSize::new(width, height));
    ui.show()?;
    for (theme, look) in [("dark", Look::Dark), ("light", Look::Light)] {
        ui.global::<Theme>().set_look(look);
        for (name, page) in gui::PAGES {
            gui::show(&ui, *page);
            i_slint_backend_testing::mock_elapsed_time(std::time::Duration::from_secs(1));
            save(&ui, &output.join(format!("{theme}-{name}.png")))?;
        }
        ui.global::<App>().set_settings_open(true);
        i_slint_backend_testing::mock_elapsed_time(std::time::Duration::from_secs(1));
        save(&ui, &output.join(format!("{theme}-settings.png")))?;
        ui.global::<App>().set_settings_open(false);
        ui.set_licences_open(true);
        i_slint_backend_testing::mock_elapsed_time(std::time::Duration::from_secs(1));
        save(&ui, &output.join(format!("{theme}-licences.png")))?;
        ui.set_licences_open(false);
    }
    let cases = [
        ("waiting", "", None),
        ("authorize", "demo unauthorized\n", None),
        ("offline", "demo offline\n", None),
        ("permissions", "demo no permissions\n", None),
        (
            "connected",
            "demo device product:panther model:Quest_3S device:panther\n",
            None,
        ),
        (
            "error",
            "",
            Some("Example ADB server error. Check the selected environment."),
        ),
    ];
    connection::initialize(&ui);
    for (theme, look) in [("dark", Look::Dark), ("light", Look::Light)] {
        ui.global::<Theme>().set_look(look);
        for (name, devices, error) in cases {
            gui::show(&ui, Page::Connect);
            connection::State::default().update(
                &ui,
                adb::Snapshot {
                    devices: adb::parse_devices(devices),
                    error: error.map(str::to_string),
                },
            );
            i_slint_backend_testing::mock_elapsed_time(std::time::Duration::from_secs(1));
            save(&ui, &output.join(format!("{theme}-live-{name}.png")))?;
        }
    }
    let device_check_cases = [
        ("reading", None),
        ("ready", Some(Ok((true, true)))),
        ("not-rooted", Some(Ok((false, true)))),
        ("not-unlocked", Some(Ok((true, false)))),
        ("read-error", Some(Err("Example check timeout"))),
    ];
    for (theme, look) in [("dark", Look::Dark), ("light", Look::Light)] {
        ui.global::<Theme>().set_look(look);
        for (name, result) in device_check_cases {
            gui::show(&ui, Page::Connect);
            let mut state = connection::State::default();
            state.update(
                &ui,
                adb::Snapshot {
                    devices: adb::parse_devices(
                        "demo device product:panther model:Quest_3S device:panther\n",
                    ),
                    error: None,
                },
            );
            let request = state.next(&ui).unwrap();
            if let Some(result) = result {
                state.finish_check(&ui, &request, result.map_err(str::to_string));
            }
            i_slint_backend_testing::mock_elapsed_time(std::time::Duration::from_secs(1));
            save(&ui, &output.join(format!("{theme}-check-{name}.png")))?;
        }
    }
    println!(
        "Rendered {} screens to {}",
        (gui::PAGES.len() + 2 + cases.len() + device_check_cases.len()) * 2,
        output.display()
    );
    Ok(())
}

fn save(ui: &q3app::ui::Main, path: &std::path::Path) -> Result<(), Box<dyn std::error::Error>> {
    let pixels = ui.window().take_snapshot()?;
    image::save_buffer(
        path,
        pixels.as_bytes(),
        pixels.width(),
        pixels.height(),
        image::ColorType::Rgba8,
    )?;
    Ok(())
}
