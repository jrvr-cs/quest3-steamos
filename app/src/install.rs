//! The planned install pipeline, shown on the Installing page before anything
//! runs. This module only describes stages; it does not download, write, or
//! run anything. This repository targets the Quest 3 only (the project can
//! only be tested on that headset); `quest3/` already has this project's
//! working installer, which this app does not yet drive. No pipeline is
//! defined here yet for either headset.
use crate::{adb::Kind, ui::CheckLine};

/// One step of a future pipeline. Unused while no pipeline is defined below.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Stage {
    pub title: &'static str,
    pub detail: &'static str,
}

/// The pipeline for a detected headset kind. Empty for no device; a single
/// placeholder stage otherwise, since this app does not drive an installer
/// yet. See `quest3/` for this project's actual, working Quest 3 installer.
pub fn stages(device: Option<Kind>) -> &'static [Stage] {
    match device {
        Some(Kind::Quest3) => QUEST3_STAGES,
        Some(Kind::Quest3S) => QUEST3S_STAGES,
        None => &[],
    }
}

const QUEST3_STAGES: &[Stage] = &[Stage {
    title: "Quest 3 pipeline",
    detail: "Not yet defined in this app. See quest3/ for this project's working installer.",
}];

const QUEST3S_STAGES: &[Stage] = &[Stage {
    title: "Quest 3S pipeline",
    detail: "Not defined in this app. For developers: see docs/Quest3S-Build.md.",
}];

/// Every stage starts "Not started": this only plans the pipeline; no stage
/// here has actually run.
pub fn as_check_lines(stages: &[Stage]) -> Vec<CheckLine> {
    stages
        .iter()
        .map(|stage| CheckLine {
            name: stage.title.into(),
            value: "Not started".into(),
            help: stage.detail.into(),
            ok: false,
            busy: false,
            info: true,
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn neither_headset_has_a_defined_pipeline_yet() {
        assert_eq!(stages(Some(Kind::Quest3)).len(), 1);
        assert_eq!(stages(Some(Kind::Quest3S)).len(), 1);
        assert!(stages(None).is_empty());
        let lines = as_check_lines(stages(Some(Kind::Quest3)));
        assert_eq!(lines[0].value, "Not started");
        assert!(!lines[0].ok);
        assert!(lines[0].help.contains("quest3/"));
    }
}
