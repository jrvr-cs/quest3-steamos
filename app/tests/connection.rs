use q3app::{
    adb, connection, gui,
    ui::{App, Headset, Page},
};
use slint::{ComponentHandle, Model};

fn snapshot(text: &str) -> adb::Snapshot {
    adb::Snapshot {
        devices: adb::parse_devices(text),
        error: None,
    }
}

#[test]
fn live_states_selection_disconnect_and_operation_boundaries() {
    i_slint_backend_testing::init_no_event_loop();
    let ui = gui::create(Page::Connect).unwrap();
    connection::initialize(&ui);
    let app = ui.global::<App>();
    let mut state = connection::State::default();
    assert!(app.get_live());
    assert!(!app.get_known());
    assert!(app.get_battery().is_empty());
    state.update(&ui, snapshot("demo-a\tunauthorized\n"));
    assert_eq!(gui::current(&ui), Page::Choose);
    assert_eq!(app.get_device_index(), -1);
    assert_eq!(app.get_connection_status(), "Allow USB debugging");
    assert!(state.next(&ui).is_none());
    assert_eq!(gui::current(&ui), Page::Choose);

    state.update(
        &ui,
        snapshot("demo-a\tdevice product:panther model:Quest_3S device:panther\n"),
    );
    assert_eq!(app.get_device_index(), 0);
    assert_eq!(app.get_headset(), Headset::Horizon);
    assert_eq!(app.get_connection_status(), "Headset connected");
    let request = state
        .next(&ui)
        .expect("selected headset starts a root/bootloader check");
    assert_eq!(gui::current(&ui), Page::Checks);
    assert!(app.get_checks_busy());
    assert!(!app.get_device_ready());
    state.finish_check(&ui, &request, Ok((true, true)));
    assert!(app.get_device_ready());
    assert!(!app.get_checks_blocked());
    assert!(
        app.get_checks_ok(),
        "root access and an unlocked bootloader let the user continue to the planned pipeline"
    );
    assert!(
        state.next(&ui).is_none(),
        "moving from Checks to Installing starts no further check"
    );
    assert_eq!(
        gui::current(&ui),
        Page::Installing,
        "continuing past a ready device shows the planned pipeline, not a running install"
    );
    assert!(
        app.get_install_stages().row_count() > 0,
        "the planned pipeline lists its stages"
    );
    assert_eq!(
        app.get_model(),
        "3S",
        "a Quest 3S must not show the real Quest 3 installer's launch button"
    );
    app.invoke_back();
    assert_eq!(gui::current(&ui), Page::Checks);
    let request = state.begin_device_check(&ui).unwrap();
    state.finish_check(&ui, &request, Ok((true, true)));
    assert!(app.get_device_ready());
    let request = state.begin_device_check(&ui).unwrap();
    state.finish_check(&ui, &request, Ok((false, true)));
    assert!(app.get_checks_blocked());
    assert!(!app.get_device_ready());
    assert!(app.get_checks_error().contains("not rooted"));
    let request = state.begin_device_check(&ui).unwrap();
    state.finish_check(&ui, &request, Ok((true, false)));
    assert!(app.get_checks_blocked());
    assert!(!app.get_device_ready());
    assert!(app.get_checks_error().contains("not bootloader-unlocked"));
    let request = state.begin_device_check(&ui).unwrap();
    state.finish_check(&ui, &request, Err("Example read failure".into()));
    assert!(app.get_checks_blocked());
    assert!(!app.get_checks_busy());
    let stale = state.begin_device_check(&ui).unwrap();
    // Backup/install itself remains unimplemented, unlike reaching the planned pipeline above.
    app.invoke_go(Page::Backup);
    app.invoke_install();
    assert_eq!(gui::current(&ui), Page::Checks);

    state.update(&ui, snapshot(""));
    assert_eq!(gui::current(&ui), Page::Connect);
    assert_eq!(app.get_device_index(), -1);
    assert_eq!(app.get_headset(), Headset::Away);
    state.finish_check(&ui, &stale, Ok((true, true)));
    assert!(
        !app.get_device_ready(),
        "ignore a check response after disconnect"
    );
    state.update(
        &ui,
        snapshot("demo-b device product:panther model:Quest_3S device:panther\n"),
    );
    assert_eq!(
        app.get_device_index(),
        -1,
        "disconnect must not silently select a different headset"
    );
    state.select(&ui, 0);
    assert_eq!(app.get_device_index(), 0);
    state.update(&ui, snapshot("demo-b device product:panther model:Quest_3S device:panther\ndemo-a device product:panther model:Quest_3S device:panther\n"));
    assert_eq!(
        app.get_device_index(),
        1,
        "selection follows device identity, not row position"
    );
    let request = state.next(&ui).unwrap();
    state.select(&ui, 0);
    state.finish_check(&ui, &request, Ok((true, true)));
    assert!(
        !app.get_device_ready(),
        "ignore a response for a different selected headset"
    );
    state.update(&ui, snapshot("demo-b offline\n"));
    assert_eq!(gui::current(&ui), Page::Choose);
    assert_eq!(app.get_device_index(), -1);
    assert_eq!(app.get_connection_status(), "Device offline");
    state.update(
        &ui,
        adb::Snapshot {
            devices: vec![],
            error: Some("Example ADB error".into()),
        },
    );
    assert_eq!(app.get_connection_status(), "ADB unavailable");
    assert_eq!(app.get_connection_detail(), "Example ADB error");
}
