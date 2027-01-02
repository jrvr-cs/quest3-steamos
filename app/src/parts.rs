//! Live setup controller. The UI owns the input pipe and consumes worker events on its timer.
use crate::{
    install::Operation,
    launch::{self, Event, Request},
    ui::{App, Main},
};
use slint::ComponentHandle;
use std::{path::PathBuf, process::ChildStdin, sync::mpsc};

#[derive(Default)]
pub struct Controller {
    active: Option<Operation>,
    events: Option<mpsc::Receiver<Event>>,
    input: Option<ChildStdin>,
    prompt: Option<u64>,
    commands: Vec<String>,
    model: &'static str,
    serial: String,
    pub adb: Option<PathBuf>,
}

impl Controller {
    pub fn connect(&mut self, ui: &Main, serial: String) {
        if self.active.is_some() {
            return;
        }
        let app = ui.global::<App>();
        self.model = match app.get_model().as_str() {
            "3" => "Quest3",
            "3S" => "Quest3S",
            _ => return,
        };
        self.serial = serial;
        self.commands.clear();
        app.set_setup_model(app.get_model());
        app.set_can_backup(false);
        app.set_can_prepare(false);
        app.set_can_boot(false);
        app.set_can_download(false);
        self.begin(ui, Operation::Capabilities);
    }

    pub fn action(&mut self, ui: &Main, serial: &str, name: &str) {
        if self.active.is_some() || self.serial != serial || !ui.global::<App>().get_device_ready()
        {
            return;
        }
        let operation = match name {
            "retry" => return self.connect(ui, serial.into()),
            "download-parts" if option_env!("APP_RELEASE").is_some() => Operation::Download,
            "prepare" if self.model == "Quest3" => Operation::Prepare,
            "backup" => Operation::Backup,
            "boot" if self.model == "Quest3" => Operation::Boot,
            _ => return,
        };
        let app = ui.global::<App>();
        let enabled = match operation {
            Operation::Download => app.get_can_download(),
            Operation::Prepare => app.get_can_prepare(),
            Operation::Backup => app.get_can_backup(),
            Operation::Boot => app.get_can_boot(),
            Operation::Capabilities => false,
        };
        if enabled && self.has(operation) {
            self.begin(ui, operation);
        }
    }

    fn has(&self, operation: Operation) -> bool {
        self.commands.iter().any(|c| c == operation.name())
    }

    fn enable_actions(&self, ui: &Main, ready: bool) {
        let app = ui.global::<App>();
        let quest3 = ready && self.model == "Quest3";
        app.set_can_backup(ready && self.has(Operation::Backup));
        app.set_can_prepare(quest3 && self.has(Operation::Prepare));
        app.set_can_boot(quest3 && self.has(Operation::Boot));
    }

    fn begin(&mut self, ui: &Main, operation: Operation) {
        let app = ui.global::<App>();
        let (tx, rx) = mpsc::channel();
        if operation == Operation::Download {
            // Do not run another action with a partially replaced release.
            self.enable_actions(ui, false);
        }
        self.active = Some(operation);
        self.events = Some(rx);
        app.set_at_work(true);
        app.set_locked_open(true);
        app.set_setup_error(false);
        app.set_can_stop(false);
        app.set_session_running(false);
        app.set_value(0.0);
        app.set_percent("".into());
        app.set_setup_status(
            match operation {
                Operation::Capabilities => "Checking available actions…",
                Operation::Download => "Checking release files…",
                Operation::Prepare => "Preparing SteamOS…",
                Operation::Backup => "Checking backup requirements…",
                Operation::Boot => "Checking the start image…",
            }
            .into(),
        );
        launch::start(
            Request {
                operation,
                model: self.model,
                serial: self.serial.clone(),
                destination: app.get_backup_dir().trim().into(),
                adb: self.adb.clone(),
            },
            tx,
        );
    }

    pub fn respond(&mut self, ui: &Main, accepted: bool) {
        let app = ui.global::<App>();
        let response = match self.prompt.take() {
            Some(id) => Some((id, accepted && app.get_device_ready())),
            None if !accepted && app.get_can_stop() => None,
            _ => return,
        };
        app.set_setup_question("".into());
        app.set_can_stop(accepted && app.get_device_ready());
        if !accepted {
            app.set_setup_status("Stopping…".into());
        }
        if let Some(pipe) = &mut self.input {
            if launch::answer(pipe, response).is_err() {
                self.input = None;
                app.set_setup_status("Lost contact with the installer helper.".into());
            }
        }
    }

    pub fn poll(&mut self, ui: &Main) {
        let app = ui.global::<App>();
        for _ in 0..512 {
            let Some(rx) = &self.events else { return };
            let event = match rx.try_recv() {
                Ok(event) => event,
                Err(mpsc::TryRecvError::Empty) => break,
                Err(mpsc::TryRecvError::Disconnected) => {
                    Event::Finished(Err("The installer worker stopped unexpectedly.".into()))
                }
            };
            match event {
                Event::Input(pipe) => {
                    self.input = Some(pipe);
                    app.set_can_stop(self.active != Some(Operation::Capabilities));
                }
                Event::Capabilities(commands) => self.commands = commands,
                Event::Message(text) => {
                    app.set_setup_status(text.into());
                    app.set_value(0.0);
                    app.set_percent("".into());
                }
                Event::Progress(done, total) => {
                    if total > 0 {
                        let value = (done as f32 / total as f32).min(1.0);
                        app.set_value(value);
                        app.set_percent(format!("{:.0}%", 100.0 * value).into());
                    }
                }
                Event::Confirm(id, message) => {
                    self.prompt = Some(id);
                    app.set_setup_question(message.into());
                    if !app.get_device_ready() {
                        self.respond(ui, false);
                    }
                }
                Event::Running => {
                    app.set_session_running(true);
                    app.set_setup_status(
                        "SteamOS is running. Keep this app open and the USB cable connected."
                            .into(),
                    );
                }
                Event::Finished(result) => {
                    let operation = self.active.take().unwrap();
                    self.events = None;
                    self.input = None;
                    self.prompt = None;
                    app.set_locked_open(false);
                    app.set_at_work(false);
                    app.set_can_stop(false);
                    app.set_session_running(false);
                    app.set_setup_question("".into());
                    app.set_percent("".into());
                    app.set_setup_error(result.is_err());
                    if operation == Operation::Capabilities && result != Ok(true) {
                        self.commands.clear();
                    }
                    let message = match result {
                        Err(error) => error,
                        Ok(false) => "Operation stopped.".into(),
                        Ok(true) => match operation {
                            Operation::Capabilities => {
                                app.set_can_download(
                                    option_env!("APP_RELEASE").is_some()
                                        && self.has(Operation::Download),
                                );
                                if app.get_can_download() && app.get_device_ready() {
                                    self.begin(ui, Operation::Download);
                                    return;
                                }
                                self.enable_actions(ui, !app.get_can_download());
                                "Ready to use local components.".into()
                            }
                            Operation::Download => {
                                self.enable_actions(ui, true);
                                "Release files are ready.".into()
                            }
                            Operation::Prepare => "SteamOS is ready for a RAM boot.".into(),
                            Operation::Backup => {
                                format!("Backup verified in {}", app.get_backup_dir())
                            }
                            Operation::Boot => "The SteamOS session ended.".into(),
                        },
                    };
                    app.set_setup_status(message.into());
                    return;
                }
            }
        }
        if self.prompt.is_some() && !app.get_device_ready() {
            self.respond(ui, false);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{connection, gui, ui::Page};
    use std::time::{Duration, Instant};

    #[test]
    #[cfg(debug_assertions)]
    fn real_capabilities_gate_the_live_controls_and_progress_survives_disconnect() {
        i_slint_backend_testing::init_no_event_loop();
        let ui = gui::create(Page::Installing).unwrap();
        connection::initialize(&ui);
        let app = ui.global::<App>();
        let mut jobs = Controller::default();
        for model in ["3", "3S"] {
            app.set_model(model.into());
            app.set_device_ready(true);
            jobs.connect(&ui, "demo".into());
            assert!(app.get_locked_open());
            app.invoke_back();
            assert_eq!(gui::current(&ui), Page::Installing);
            let deadline = Instant::now() + Duration::from_secs(10);
            while app.get_at_work() {
                assert!(Instant::now() < deadline);
                jobs.poll(&ui);
                std::thread::sleep(Duration::from_millis(10));
            }
            assert!(app.get_can_backup(), "{}", app.get_setup_status());
            assert_eq!(app.get_can_prepare(), model == "3");
            assert_eq!(app.get_can_boot(), model == "3");
            assert!(!app.get_locked_open());
        }
        jobs.action(&ui, "demo", "boot");
        jobs.action(&ui, "different", "backup");
        assert!(!app.get_at_work());
        let (tx, rx) = mpsc::channel();
        jobs.events = Some(rx);
        jobs.active = Some(Operation::Backup);
        tx.send(Event::Message("Copying".into())).unwrap();
        tx.send(Event::Progress(123, 246)).unwrap();
        jobs.poll(&ui);
        assert_eq!(app.get_percent(), "50%");
        app.set_device_ready(false);
        tx.send(Event::Confirm(1, "Continue?".into())).unwrap();
        jobs.poll(&ui);
        assert!(app.get_setup_question().is_empty());
        tx.send(Event::Finished(Err("Storage full".into())))
            .unwrap();
        jobs.poll(&ui);
        assert!(app.get_setup_error());
        assert_eq!(app.get_setup_status(), "Storage full");
    }
}
