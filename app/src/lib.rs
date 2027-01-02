//! Native UI shell. Device operations belong in a separate backend, not in the views.
pub mod adb;
pub mod connection;
pub mod gui;
pub mod install;
pub mod lang;
pub mod launch;
pub mod parts;
pub mod ui {
    slint::include_modules!();
}
