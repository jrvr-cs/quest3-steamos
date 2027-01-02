//! Native UI shell. Device operations belong in a separate backend, not in the views.
pub mod adb;
mod bundle;
pub mod connection;
pub mod gui;
pub mod install;
mod installer;
pub mod lang;
pub mod launch;
pub mod parts;
pub mod ui {
    slint::include_modules!();
}
