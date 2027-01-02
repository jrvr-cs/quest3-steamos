//! Build-time catalogue discovery and English fallback, matching the upstream layout.
use crate::ui::{App, Main, T};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::collections::BTreeMap;

include!(concat!(env!("OUT_DIR"), "/lang.rs"));

pub fn apply(ui: &Main, index: usize) {
    let english: BTreeMap<String, String> = serde_json::from_str(
        LANGS
            .iter()
            .find(|(code, _)| *code == "en")
            .expect("English catalogue")
            .1,
    )
    .expect("valid English catalogue");
    let selected: BTreeMap<String, String> =
        serde_json::from_str(LANGS.get(index).unwrap_or(&LANGS[0]).1).expect("validated catalogue");
    let text = |key: &str| {
        selected
            .get(key)
            .or_else(|| english.get(key))
            .cloned()
            .unwrap_or_default()
    };
    fill(&ui.global::<T>(), text);
    ui.global::<App>()
        .set_languages(ModelRc::new(VecModel::from(
            LANGS
                .iter()
                .map(|(code, json)| {
                    let strings: BTreeMap<String, String> = serde_json::from_str(json).unwrap();
                    strings
                        .get("language-name")
                        .map(String::as_str)
                        .unwrap_or(code)
                        .into()
                })
                .collect::<Vec<_>>(),
        )));
    ui.global::<App>()
        .set_language(index.min(LANGS.len() - 1) as i32);
}

/// English stays the default even when another catalogue sorts before it.
pub fn default_index() -> usize {
    LANGS
        .iter()
        .position(|(code, _)| *code == "en")
        .expect("English catalogue")
}
