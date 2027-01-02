use q3app::{
    gui,
    ui::{App, Look, Page, Theme},
};
use slint::ComponentHandle;

#[test]
fn preview_navigation_settings_and_attribution() {
    i_slint_backend_testing::init_no_event_loop();
    let ui = gui::create(Page::Welcome).unwrap();
    let app = ui.global::<App>();
    assert_eq!(gui::current(&ui), Page::Welcome);
    app.invoke_start();
    assert_eq!(gui::current(&ui), Page::Connect);
    app.invoke_next();
    assert_eq!(gui::current(&ui), Page::Choose);
    app.invoke_next();
    assert_eq!(gui::current(&ui), Page::Checks);
    assert!(
        !app.get_checks_ok(),
        "sample data must not pass real installation checks"
    );
    for (index, (_, page)) in gui::PAGES.iter().enumerate() {
        ui.invoke_preview_page(index as i32);
        assert_eq!(gui::current(&ui), *page);
        assert_eq!(ui.get_preview_index(), index as i32);
        assert!(!app.get_at_work());
    }
    app.invoke_set_look(2);
    assert_eq!(ui.global::<Theme>().get_look(), Look::Light);
    app.invoke_open_licences();
    assert!(ui.get_licences_open());
    assert!(
        ui.get_licence_text()
            .contains("Quest1-SteamOS contributors")
    );
    app.invoke_open_files();
    assert!(app.get_flash().contains("not connected"));
}
