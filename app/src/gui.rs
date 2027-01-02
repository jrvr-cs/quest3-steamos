//! Shared UI controller. Live connection callbacks are supplied by connection.rs.
use crate::{
    adb, install, lang,
    ui::{App, CheckLine, Choice, Device, Headset, Look, Main, Pad, Page, Part, Stop, Theme},
};
use slint::winit_030::WinitWindowAccessor;
use slint::{ComponentHandle, ModelRc, VecModel};

pub const PAGES: &[(&str, Page)] = &[
    ("app-update", Page::AppUpdate),
    ("welcome", Page::Welcome),
    ("driver", Page::Driver),
    ("connect", Page::Connect),
    ("choose", Page::Choose),
    ("wrong", Page::Wrong),
    ("checks", Page::Checks),
    ("locked", Page::Locked),
    ("backup", Page::Backup),
    ("backing-up", Page::BackingUp),
    ("backup-stopped", Page::BackupStopped),
    ("meta-offer", Page::MetaOffer),
    ("meta-updating", Page::MetaUpdating),
    ("meta-stopped", Page::MetaStopped),
    ("pads", Page::Pads),
    ("confirm", Page::Confirm),
    ("installing", Page::Installing),
    ("stopped", Page::Stopped),
    ("done", Page::Done),
    ("headset", Page::Headset),
    ("update", Page::Update),
    ("help", Page::Help),
    ("dead", Page::Dead),
    ("horizon", Page::Horizon),
    ("keep", Page::Keep),
    ("restore", Page::Restore),
    ("saves", Page::Saves),
    ("operation", Page::Operation),
];

fn model<T: Clone + 'static>(values: Vec<T>) -> ModelRc<T> {
    ModelRc::new(VecModel::from(values))
}

pub fn set_look(ui: &Main, n: i32) {
    ui.global::<App>().set_look(n);
    ui.global::<Theme>().set_look(match n {
        1 => Look::Dark,
        2 => Look::Light,
        _ => Look::System,
    });
}

pub fn current(ui: &Main) -> Page {
    if ui.get_front_b() {
        ui.get_page_b()
    } else {
        ui.get_page_a()
    }
}

/// Reuse upstream's alternating views so adjacent pages slide in the same direction.
pub fn show(ui: &Main, page: Page) {
    let previous = current(ui);
    let old = PAGES.iter().position(|(_, p)| *p == previous).unwrap_or(0);
    let index = PAGES.iter().position(|(_, p)| *p == page).unwrap_or(0);
    let place = ui.get_place() + if index >= old { 1.0 } else { -1.0 };
    if ui.get_front_b() {
        ui.set_page_a(page);
        ui.set_slot_a(place);
    } else {
        ui.set_page_b(page);
        ui.set_slot_b(place);
    }
    ui.set_place(place);
    ui.set_front_b(!ui.get_front_b());
    ui.set_preview_index(index as i32);
    let app = ui.global::<App>();
    let step = match page {
        Page::Driver | Page::Connect | Page::Choose | Page::Wrong | Page::Checks | Page::Locked => {
            1
        }
        Page::Backup | Page::BackingUp | Page::BackupStopped => 2,
        Page::MetaOffer | Page::MetaUpdating | Page::MetaStopped | Page::Pads | Page::Confirm => 3,
        Page::Installing | Page::Stopped | Page::Done => 4,
        _ => 0,
    };
    app.set_step(step);
    app.set_step_value(if page == Page::Done { 1.0 } else { 0.35 });
    app.set_step_works(matches!(
        page,
        Page::Installing | Page::BackingUp | Page::MetaUpdating
    ));
    app.set_step_failed(matches!(
        page,
        Page::Stopped | Page::BackupStopped | Page::MetaStopped
    ));
    // Preview navigation always remains available, including on progress/error screens.
    app.set_at_work(false);
    app.set_flash("".into());
}

pub fn create(initial: Page) -> Result<Main, slint::PlatformError> {
    let ui = Main::new()?;
    lang::apply(&ui, lang::default_index());
    ui.set_preview_pages(model(PAGES.iter().map(|(s, _)| (*s).into()).collect()));
    ui.set_licence_text(include_str!("../THIRD_PARTY_NOTICES.txt").into());
    let app = ui.global::<App>();
    app.set_version(concat!(env!("APP_VERSION"), " · preview").into());
    app.set_app_current(false);
    app.set_model("3S".into());
    app.set_headset(Headset::Usb);
    app.set_headset_state("Sample connection".into());
    app.set_known(true);
    app.set_any_headset(true);
    app.set_battery("82 % · sample".into());
    app.set_battery_value(0.82);
    app.set_storage("24 GB / 128 GB · sample".into());
    app.set_storage_value(0.1875);
    app.set_system("Development preview".into());
    app.set_message("Sample data. Device operations are not connected.".into());
    app.set_devices(model(vec![Device {
        name: "Meta Quest 3S".into(),
        detail: "Sample device for UI preview".into(),
        state: "Preview".into(),
        ok: true,
    }]));
    app.set_checks(model(vec![
        CheckLine {
            name: "Headset".into(),
            value: "Meta Quest 3S (sample)".into(),
            ok: true,
            ..Default::default()
        },
        CheckLine {
            name: "USB connection".into(),
            value: "Sample data".into(),
            ok: true,
            ..Default::default()
        },
        CheckLine {
            name: "Installer backend".into(),
            value: "Not connected".into(),
            help: "This build previews the interface only.".into(),
            ..Default::default()
        },
    ]));
    app.set_checks_ok(false);
    app.set_install_stages(model(install::as_check_lines(install::stages(Some(
        adb::Kind::Quest3S,
    )))));
    app.set_backup_dir("Example backup folder".into());
    app.set_backup_size("12 GB · sample".into());
    app.set_backup_time("8 minutes · sample".into());
    app.set_steamos_size("8 GB · sample".into());
    app.set_steamos_time("5 minutes · sample".into());
    app.set_backup_count("1 sample backup".into());
    app.set_saves_count("1 sample archive".into());
    let choices = || {
        model(vec![Choice {
            name: "Sample backup".into(),
            detail: "Example only; no backup file is used".into(),
        }])
    };
    app.set_horizon_choices(choices());
    app.set_steamos_choices(choices());
    app.set_saves_choices(choices());
    app.set_pads(model(vec![Pad {
        name: "Sample controllers".into(),
        state: "Preview".into(),
        ok: true,
    }]));
    app.set_parts(model(vec![
        Part {
            start: 0.0,
            weight: 0.25,
            working: false,
        },
        Part {
            start: 0.25,
            weight: 0.55,
            working: true,
        },
        Part {
            start: 0.8,
            weight: 0.2,
            working: false,
        },
    ]));
    app.set_value(0.42);
    app.set_percent("42 % · sample".into());
    app.set_remains("Example progress".into());
    app.set_step_name("Previewing the progress layout".into());
    app.set_step_detail("No installation is running.".into());
    app.set_log(
        "UI preview initialized.\nNo device operations are connected.\nProgress is sample data."
            .into(),
    );
    app.set_tips(model(vec![
        "The same theme and widgets are shared by every page.".into(),
    ]));
    app.set_stop(Stop::Failed);
    app.set_stop_why("Example interrupted operation".into());
    app.set_stop_help("This is a preview of the recovery layout. No device was changed.".into());
    app.set_backup_why("Example backup interruption".into());
    app.set_backup_help("Sample data; no files were read or written.".into());
    app.set_meta_title("Example system update".into());
    app.set_meta_versions("Sample update information".into());
    app.set_meta_why("Example update interruption".into());
    app.set_meta_help("Preview only.".into());
    app.set_job_state("Previewing the application update layout".into());
    app.set_job_detail("Sample data".into());
    app.set_job_value(0.42);
    app.set_update_title("Example update".into());
    app.set_update_news("Release notes appear here when a backend is connected.".into());
    app.set_update_back("Previous version · sample".into());
    app.set_operation_title("Example operation".into());
    app.set_operation_end("Sample completion message".into());
    app.set_operation_button("Back to headset".into());
    bind(&ui);
    show(&ui, initial);
    Ok(ui)
}

fn action(ui: &Main, name: &str, value: i32) {
    let app = ui.global::<App>();
    if app.get_live() {
        match name {
            "start" | "reinstall" => {
                show(ui, Page::Connect);
                return;
            }
            "already" => {
                show(ui, Page::Headset);
                return;
            }
            "back" => {
                show(
                    ui,
                    match current(ui) {
                        Page::Checks => Page::Choose,
                        Page::Installing => Page::Checks,
                        _ => Page::Welcome,
                    },
                );
                return;
            }
            "see-first-start" => {
                show(ui, Page::Welcome);
                return;
            }
            "set-look" | "set-language" | "settings-closed" | "open-licences" | "minimise"
            | "maximise" | "close" | "drag" | "resize" => {}
            _ => {
                app.set_flash("Installation and device management are not connected yet.".into());
                return;
            }
        }
    }
    let destination = match name {
        "start" | "reinstall" => Some(Page::Connect),
        "already" | "choose-headset" | "operation-close" => Some(Page::Headset),
        "see-first-start" => Some(Page::Welcome),
        "pick-device" | "check-again" => Some(Page::Checks),
        "do-backup" | "retry-backup" => Some(Page::BackingUp),
        "no-backup" | "use-backup" | "skip-pads" => Some(Page::Confirm),
        "do-meta" => Some(Page::MetaUpdating),
        "skip-meta" => Some(Page::Pads),
        "install" | "resume" => Some(Page::Installing),
        "do-keep" | "restore-steamos" | "do-saves" | "put-saves" | "repair" | "rollback"
        | "to-horizon" => Some(Page::Operation),
        "see-update" => Some(Page::Update),
        "back" => {
            let index = PAGES
                .iter()
                .position(|(_, p)| *p == current(ui))
                .unwrap_or(0);
            Some(PAGES[index.saturating_sub(1)].1)
        }
        "next" => Some(match current(ui) {
            Page::Connect => Page::Choose,
            Page::Choose => Page::Checks,
            Page::Checks => Page::Backup,
            Page::BackingUp => Page::Confirm,
            Page::Confirm => Page::Installing,
            Page::Installing => Page::Done,
            _ => Page::Headset,
        }),
        "set-look" => {
            set_look(ui, value);
            None
        }
        "set-language" => {
            lang::apply(ui, value.max(0) as usize);
            if app.get_live() {
                crate::connection::live_copy(ui);
            }
            None
        }
        "set-channel" => {
            app.set_channel(value);
            None
        }
        "set-app-channel" => {
            app.set_app_channel(value);
            None
        }
        "set-installs" => {
            app.set_installs(value);
            None
        }
        "set-logs" => {
            app.set_logs(value != 0);
            None
        }
        "skip-intro" => {
            app.set_intro(0.0);
            None
        }
        "settings-closed" | "read-log" => None,
        "open-licences" => {
            app.set_settings_open(false);
            ui.set_licences_open(true);
            None
        }
        "minimise" => {
            ui.window().set_minimized(true);
            None
        }
        "maximise" => {
            let maximised = !ui.window().is_maximized();
            ui.window().set_maximized(maximised);
            app.set_maximised(maximised);
            None
        }
        "close" => {
            let _ = slint::quit_event_loop();
            None
        }
        "drag" => {
            ui.window().with_winit_window(|window| {
                let _ = window.drag_window();
            });
            None
        }
        "resize" => {
            use slint::winit_030::winit::window::ResizeDirection as D;
            let sides = [
                D::North,
                D::NorthEast,
                D::East,
                D::SouthEast,
                D::South,
                D::SouthWest,
                D::West,
                D::NorthWest,
            ];
            ui.window().with_winit_window(|window| {
                let _ = window.drag_resize_window(sides[value.clamp(0, 7) as usize]);
            });
            None
        }
        _ => {
            app.set_flash("UI preview: this action is not connected to a backend.".into());
            None
        }
    };
    if let Some(page) = destination {
        show(ui, page);
    }
}

fn bind(ui: &Main) {
    let app = ui.global::<App>();
    let weak = ui.as_weak();
    ui.on_preview_page(move |index| {
        if let (Some(ui), Some((_, page))) = (weak.upgrade(), PAGES.get(index.max(0) as usize)) {
            if !ui.global::<App>().get_live() {
                show(&ui, *page);
            }
        }
    });
    let weak = ui.as_weak();
    app.on_do_saves(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "do-saves", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_pick_saves(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "pick-saves", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_put_saves(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "put-saves", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_do_meta(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "do-meta", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_skip_meta(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "skip-meta", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_skip_pads(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "skip-pads", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_read_log(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "read-log", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_choose_headset(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "choose-headset", value);
        }
    });
    let weak = ui.as_weak();
    app.on_forget_headset(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "forget-headset", value);
        }
    });
    let weak = ui.as_weak();
    app.on_do_keep(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "do-keep", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_pick_steamos(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "pick-steamos", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_restore_steamos(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "restore-steamos", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_kept(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-kept", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_start(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "start", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_already(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "already", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_back(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "back", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_next(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "next", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_skip_intro(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "skip-intro", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_install_driver(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "install-driver", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_allow_usb(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "allow-usb", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_pick_device(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "pick-device", value);
        }
    });
    let weak = ui.as_weak();
    app.on_open_queststack(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-queststack", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_check_again(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "check-again", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_quest3_installer(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-quest3-installer", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_do_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "do-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_no_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "no-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_use_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "use-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_pick_folder(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "pick-folder", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_folder(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-folder", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_cancel_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "cancel-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_retry_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "retry-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_install(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "install", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_resume(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "resume", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_copy_log(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "copy-log", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_logs(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-logs", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_copy_report(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "copy-report", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_fetch_logs(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "fetch-logs", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_go(move |page| {
        if let Some(ui) = weak.upgrade() {
            if ui.global::<App>().get_live() {
                crate::connection::go(&ui, page);
            } else {
                show(&ui, page);
            }
        }
    });
    let weak = ui.as_weak();
    app.on_open_files(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-files", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_shell(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-shell", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_see_update(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "see-update", value as i32);
        }
    });
    let weak = ui.as_weak();
    app.on_do_update(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "do-update", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_restart_headset(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "restart-headset", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_release(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-release", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_start_steamos(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "start-steamos", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_repair(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "repair", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_rollback(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "rollback", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_reinstall(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "reinstall", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_pick_backup(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "pick-backup", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_to_horizon(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "to-horizon", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_operation_close(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "operation-close", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_set_language(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-language", value);
        }
    });
    let weak = ui.as_weak();
    app.on_set_look(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-look", value);
        }
    });
    let weak = ui.as_weak();
    app.on_set_channel(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-channel", value);
        }
    });
    let weak = ui.as_weak();
    app.on_set_app_channel(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-app-channel", value);
        }
    });
    let weak = ui.as_weak();
    app.on_settings_closed(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "settings-closed", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_set_installs(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-installs", value);
        }
    });
    let weak = ui.as_weak();
    app.on_set_logs(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "set-logs", value as i32);
        }
    });
    let weak = ui.as_weak();
    app.on_see_first_start(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "see-first-start", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_github(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-github", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_issue(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-issue", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_open_licences(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "open-licences", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_minimise(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "minimise", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_maximise(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "maximise", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_close(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "close", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_drag(move || {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "drag", 0);
        }
    });
    let weak = ui.as_weak();
    app.on_resize(move |value| {
        if let Some(ui) = weak.upgrade() {
            action(&ui, "resize", value);
        }
    });
}
