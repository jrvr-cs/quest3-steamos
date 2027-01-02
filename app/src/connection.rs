//! Live ADB inventory and UI selection. Installation remains a separate backend.
use crate::{
    adb::{self, Snapshot, Status},
    gui,
    ui::{App, CheckLine, Device, Headset, Main, Page, T},
};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::{cell::RefCell, rc::Rc, sync::mpsc, time::Duration};

enum Request {
    Refresh,
    Check(CheckRequest),
    Stop,
}

#[derive(Debug, Clone)]
pub struct CheckRequest {
    serial: String,
    generation: u64,
}

/// Root access and bootloader lock state, each read with one fixed, read-only
/// ADB command (see src/adb.rs). Replaces a prior firmware-build allowlist
/// check; nothing here writes to the device.
#[derive(Default)]
enum CheckState {
    #[default]
    Idle,
    Reading,
    Done {
        root: bool,
        unlocked: bool,
    },
    Failed(String),
}

pub struct Monitor {
    _timer: slint::Timer,
    requests: mpsc::Sender<Request>,
}

impl Drop for Monitor {
    fn drop(&mut self) {
        let _ = self.requests.send(Request::Stop);
    }
}

#[derive(Default)]
pub struct State {
    snapshot: Snapshot,
    selected: Option<String>,
    received: bool,
    generation: u64,
    check: CheckState,
}

impl State {
    pub fn update(&mut self, ui: &Main, snapshot: Snapshot) {
        let previous = self.selected_device().cloned();
        let changed = !self.received || self.snapshot != snapshot;
        self.received = true;
        self.snapshot = snapshot;
        if self.selected.is_none() {
            let mut ready = self.snapshot.devices.iter().filter(|d| d.ready());
            if let (Some(device), None) = (ready.next(), ready.next()) {
                self.selected = Some(device.serial.clone());
            }
        }
        if previous.as_ref() != self.selected_device() {
            self.invalidate_check();
        }
        if changed {
            self.render(ui);
        } else {
            ui.global::<App>().set_connection_busy(false);
        }
        let page = gui::current(ui);
        if page == Page::Connect && !self.snapshot.devices.is_empty() {
            gui::show(ui, Page::Choose);
        } else if matches!(page, Page::Checks | Page::Choose) && self.snapshot.devices.is_empty() {
            gui::show(ui, Page::Connect);
        } else if page == Page::Checks && self.selected_device().is_none() {
            gui::show(ui, Page::Choose);
        }
    }

    fn selected_device(&self) -> Option<&adb::Device> {
        self.snapshot
            .devices
            .iter()
            .find(|d| Some(&d.serial) == self.selected.as_ref() && d.ready())
    }

    pub fn select(&mut self, ui: &Main, index: i32) {
        if let Some(device) = usize::try_from(index)
            .ok()
            .and_then(|i| self.snapshot.devices.get(i))
            .filter(|d| d.ready())
        {
            if self.selected.as_ref() != Some(&device.serial) {
                self.generation = self.generation.wrapping_add(1);
                self.check = CheckState::Idle;
            }
            self.selected = Some(device.serial.clone());
        }
        self.render(ui);
    }

    pub fn next(&mut self, ui: &Main) -> Option<CheckRequest> {
        match gui::current(ui) {
            Page::Choose | Page::Connect if self.selected_device().is_some() => {
                gui::show(ui, Page::Checks);
                return self.begin_device_check(ui);
            }
            Page::Checks
                if matches!(
                    self.check,
                    CheckState::Done {
                        root: true,
                        unlocked: true
                    }
                ) =>
            {
                gui::show(ui, Page::Installing);
                ui.global::<App>().set_step(0);
                ui.global::<App>().set_step_works(false);
            }
            _ => {}
        }
        None
    }

    fn invalidate_check(&mut self) {
        self.generation = self.generation.wrapping_add(1);
        self.check = CheckState::Idle;
    }

    pub fn begin_device_check(&mut self, ui: &Main) -> Option<CheckRequest> {
        if matches!(self.check, CheckState::Reading) {
            return None;
        }
        let serial = self.selected_device()?.serial.clone();
        self.generation = self.generation.wrapping_add(1);
        self.check = CheckState::Reading;
        self.render(ui);
        Some(CheckRequest {
            serial,
            generation: self.generation,
        })
    }

    pub fn finish_check(
        &mut self,
        ui: &Main,
        request: &CheckRequest,
        result: Result<(bool, bool), String>,
    ) {
        // A result from before a disconnect or a different selection cannot pass this check.
        if request.generation != self.generation
            || self.selected.as_ref() != Some(&request.serial)
            || self.selected_device().is_none()
        {
            return;
        }
        self.check = match result {
            Ok((root, unlocked)) => CheckState::Done { root, unlocked },
            Err(error) => CheckState::Failed(error),
        };
        self.render(ui);
    }

    fn render(&self, ui: &Main) {
        let app = ui.global::<App>();
        let selected = self.selected_device();
        let devices = &self.snapshot.devices;
        app.set_connection_busy(false);
        app.set_devices(ModelRc::new(VecModel::from(
            devices
                .iter()
                .map(|device| Device {
                    name: device.title().into(),
                    detail: format!(
                        "{} · device ending {}",
                        if device.product.is_empty() {
                            "Identity not available"
                        } else {
                            &device.product
                        },
                        device.suffix()
                    )
                    .into(),
                    state: device.state().into(),
                    ok: device.ready(),
                })
                .collect::<Vec<_>>(),
        )));
        app.set_device_index(
            selected
                .and_then(|selected| devices.iter().position(|d| d.serial == selected.serial))
                .map(|i| i as i32)
                .unwrap_or(-1),
        );
        app.set_any_headset(devices.iter().any(|d| d.is_quest()));
        app.set_model(
            selected
                .and_then(|d| d.headset())
                .map(|h| h.short())
                .unwrap_or("")
                .into(),
        );
        app.set_headset(if selected.is_some() {
            Headset::Horizon
        } else {
            Headset::Away
        });
        app.set_headset_state(
            if selected.is_some() {
                "ADB connected"
            } else {
                "Not connected"
            }
            .into(),
        );
        app.set_system(
            if selected.is_some() {
                "Android / Horizon OS"
            } else {
                ""
            }
            .into(),
        );
        app.set_about(
            selected
                .map(|d| format!("{} · device ending {}", d.product, d.suffix()))
                .unwrap_or_default()
                .into(),
        );
        let (title, detail) = if let Some(error) = &self.snapshot.error {
            ("ADB unavailable", error.clone())
        } else if let Some(device) = selected {
            (
                "Headset connected",
                format!("{} is authorized over USB debugging.", device.title()),
            )
        } else if devices.iter().any(|d| d.ready()) {
            (
                "Choose a headset",
                "Select a connected Quest 3 or Quest 3S to inspect its connection.".into(),
            )
        } else if devices.iter().any(|d| d.status == Status::Unauthorized) {
            ("Allow USB debugging", "Put on the headset and allow USB debugging for this computer. The list updates automatically.".into())
        } else if devices.iter().any(|d| d.status == Status::NoPermissions) {
            ("USB permission required", "ADB cannot open this device. Check your Linux Android USB/udev permissions, then press Refresh.".into())
        } else if devices.iter().any(|d| d.status == Status::Offline) {
            (
                "Device offline",
                "Reconnect the USB data cable and check the headset's USB debugging prompt.".into(),
            )
        } else if devices.is_empty() {
            ("Waiting for a headset", "Connect your Quest 3 or Quest 3S with a USB data cable and enable USB debugging. In WSL, the app must reach the same ADB server as your terminal.".into())
        } else {
            ("No supported headset", "ADB sees a device, but an authorized Meta Quest 3 or Meta Quest 3S has not been identified. Other Android devices are shown for reference.".into())
        };
        app.set_connection_status(title.into());
        app.set_connection_detail(detail.clone().into());
        app.set_message(detail.into());
        let (root_value, root_ok, unlock_value, unlock_ok, busy, check_error) = match &self.check {
            CheckState::Idle => (
                "Not checked".to_string(),
                false,
                "Not checked".to_string(),
                false,
                false,
                String::new(),
            ),
            CheckState::Reading => (
                "Reading…".to_string(),
                false,
                "Reading…".to_string(),
                false,
                true,
                String::new(),
            ),
            CheckState::Done { root, unlocked } => (
                if *root { "Rooted" } else { "Not rooted" }.to_string(),
                *root,
                if *unlocked { "Unlocked" } else { "Locked" }.to_string(),
                *unlocked,
                false,
                if *root && *unlocked {
                    String::new()
                } else {
                    format!(
                        "This headset is {}. Continuing requires both root access and an unlocked bootloader.",
                        match (*root, *unlocked) {
                            (false, false) => "neither rooted nor bootloader-unlocked",
                            (false, true) => "not rooted",
                            (true, false) => "not bootloader-unlocked",
                            (true, true) => unreachable!(),
                        }
                    )
                },
            ),
            CheckState::Failed(error) => (
                "Could not read".to_string(),
                false,
                "Could not read".to_string(),
                false,
                false,
                format!(
                    "Could not check root access and bootloader lock state: {error} Check the headset's ADB connection and try again."
                ),
            ),
        };
        let ready = matches!(
            self.check,
            CheckState::Done {
                root: true,
                unlocked: true
            }
        );
        app.set_checks_blocked(!check_error.is_empty());
        app.set_checks_error(check_error.into());
        app.set_device_ready(ready);
        app.set_checks(ModelRc::new(VecModel::from(vec![
            CheckLine {
                name: "Headset".into(),
                value: selected
                    .map(|d| d.title())
                    .unwrap_or("Not connected")
                    .into(),
                ok: selected.is_some(),
                ..Default::default()
            },
            CheckLine {
                name: "ADB authorization".into(),
                value: if selected.is_some() {
                    "Connected"
                } else {
                    "Waiting"
                }
                .into(),
                ok: selected.is_some(),
                ..Default::default()
            },
            CheckLine {
                name: "Root access".into(),
                value: root_value.into(),
                ok: root_ok,
                busy,
                info: true,
                ..Default::default()
            },
            CheckLine {
                name: "Bootloader".into(),
                value: unlock_value.into(),
                ok: unlock_ok,
                busy,
                info: true,
                ..Default::default()
            },
        ])));
        app.set_checks_ok(ready);
        app.set_checks_busy(busy);
    }
}

pub fn live_copy(ui: &Main) {
    let strings = ui.global::<T>();
    strings.set_welcome_text("Connect your headset to back up Quest OS or try SteamOS on a Quest 3. Quest 3S backup is experimental.".into());
    strings.set_start("Connect headset".into());
    strings.set_already("View headset".into());
}

/// Switch off all preview fixtures before a worker can publish real device data.
pub fn initialize(ui: &Main) {
    let app = ui.global::<App>();
    app.set_live(true);
    app.set_version(env!("APP_VERSION").into());
    app.set_known(false);
    app.set_battery("".into());
    app.set_storage("".into());
    app.set_system_next("".into());
    app.set_backup_count("".into());
    app.set_saves_count("".into());
    app.set_backup_dir("".into());
    if let Some(home) = std::env::home_dir() {
        app.set_backup_dir(
            home.join("Documents/Quest3-SteamOS/Backups")
                .to_string_lossy()
                .as_ref()
                .into(),
        );
    }
    app.set_backup_size("".into());
    app.set_backup_time("".into());
    app.set_steamos_size("".into());
    app.set_steamos_time("".into());
    app.set_saves_choices(Default::default());
    app.set_steamos_choices(Default::default());
    app.set_horizon_choices(Default::default());
    app.set_parts(Default::default());
    app.set_value(0.0);
    app.set_percent("".into());
    State::default().render(ui);
    app.set_connection_busy(true);
    app.set_connection_status("Looking for a headset".into());
    live_copy(ui);
}

pub fn allowed_page(page: Page) -> bool {
    matches!(
        page,
        Page::Welcome | Page::Connect | Page::Choose | Page::Checks | Page::Headset | Page::Help
    )
}

pub fn go(ui: &Main, page: Page) {
    if ui.global::<App>().get_at_work() {
        return;
    }
    if allowed_page(page) {
        gui::show(ui, page);
    } else {
        ui.global::<App>()
            .set_flash("This action is unavailable in live mode.".into());
    }
}

pub fn start(ui: &Main, config: adb::Config) -> Monitor {
    initialize(ui);
    let (requests, commands) = mpsc::channel();
    let (updates, results) = mpsc::sync_channel(1);
    let (check_updates, check_results) = mpsc::channel();
    let controller = Rc::new(RefCell::new(crate::parts::Controller::default()));
    controller.borrow_mut().adb = config
        .launchers
        .first()
        .filter(|p| p.is_absolute())
        .cloned();
    let live = controller.clone();
    let server = config.server;
    std::thread::spawn(move || {
        let mut scanner = adb::Scanner::new(config);
        let mut request = Request::Refresh;
        loop {
            if matches!(request, Request::Stop) {
                break;
            }
            let snapshot = scanner.look();
            let check_ready = match &request {
                Request::Check(request) => snapshot
                    .devices
                    .iter()
                    .any(|d| d.serial == request.serial && d.ready()),
                _ => false,
            };
            match updates.try_send(snapshot) {
                Err(mpsc::TrySendError::Disconnected(_)) => break,
                _ => {}
            }
            if let Request::Check(request) = request {
                let result = if check_ready {
                    adb::read_root(server, &request.serial).and_then(|root| {
                        adb::read_bootloader_unlocked(server, &request.serial)
                            .map(|unlocked| (root, unlocked))
                    })
                } else {
                    Err("The selected headset is no longer connected and authorized.".to_string())
                };
                if check_updates.send((request, result)).is_err() {
                    break;
                }
            }
            request = match commands.recv_timeout(Duration::from_secs(1)) {
                Ok(request) => request,
                Err(mpsc::RecvTimeoutError::Timeout) => Request::Refresh,
                Err(_) => break,
            };
        }
    });
    let state = Rc::new(RefCell::new(State::default()));
    let weak = ui.as_weak();
    let shared = state.clone();
    let timer = slint::Timer::default();
    timer.start(
        slint::TimerMode::Repeated,
        Duration::from_millis(100),
        move || {
            if let Some(ui) = weak.upgrade() {
                let mut state = shared.borrow_mut();
                if let Some(snapshot) = results.try_iter().last() {
                    state.update(&ui, snapshot);
                }
                for (request, result) in check_results.try_iter() {
                    state.finish_check(&ui, &request, result);
                }
                live.borrow_mut().poll(&ui);
            }
        },
    );
    let app = ui.global::<App>();
    let weak = ui.as_weak();
    let shared = state.clone();
    app.on_pick_device(move |index| {
        if let Some(ui) = weak.upgrade() {
            shared.borrow_mut().select(&ui, index);
        }
    });
    let weak = ui.as_weak();
    let shared = state.clone();
    let checks = requests.clone();
    let next = controller.clone();
    app.on_next(move || {
        if let Some(ui) = weak.upgrade() {
            let previous = gui::current(&ui);
            if let Some(request) = shared.borrow_mut().next(&ui) {
                let _ = checks.send(Request::Check(request));
            }
            if previous == Page::Checks && gui::current(&ui) == Page::Installing {
                if let Some(device) = shared.borrow().selected_device() {
                    next.borrow_mut().connect(&ui, device.serial.clone());
                }
            }
        }
    });
    let weak = ui.as_weak();
    let refresh = requests.clone();
    let selection = state.clone();
    app.on_check_again(move || {
        if let Some(ui) = weak.upgrade() {
            if gui::current(&ui) == Page::Checks {
                if let Some(request) = state.borrow_mut().begin_device_check(&ui) {
                    let _ = refresh.send(Request::Check(request));
                }
            } else {
                ui.global::<App>().set_connection_busy(true);
                let _ = refresh.send(Request::Refresh);
            }
        }
    });
    let weak = ui.as_weak();
    let jobs = controller.clone();
    app.on_backend_action(move |name| {
        if let Some(ui) = weak.upgrade() {
            if gui::current(&ui) == Page::Installing {
                if let Some(device) = selection.borrow().selected_device() {
                    jobs.borrow_mut().action(&ui, &device.serial, &name);
                }
            }
        }
    });
    let weak = ui.as_weak();
    app.on_open_quest3_installer(move || {
        if let Some(ui) = weak.upgrade() {
            ui.global::<App>().set_flash("Opening the installer…".into());
        }
        let weak = weak.clone();
        std::thread::spawn(move || {
            let text = match crate::installer::open() {
                Ok(()) => "The installer is open in its own window.".to_string(),
                Err(error) => error,
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.global::<App>().set_flash(text.into());
            });
        });
    });
    let weak = ui.as_weak();
    app.on_backend_answer(move |accepted| {
        if let Some(ui) = weak.upgrade() {
            controller.borrow_mut().respond(&ui, accepted);
        }
    });
    let weak = ui.as_weak();
    ui.window().on_close_requested(move || {
        if weak
            .upgrade()
            .is_some_and(|ui| ui.global::<App>().get_locked_open())
        {
            slint::CloseRequestResponse::KeepWindowShown
        } else {
            slint::CloseRequestResponse::HideWindow
        }
    });
    Monitor {
        _timer: timer,
        requests,
    }
}
