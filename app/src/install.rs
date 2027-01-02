//! Supported operations and their names in the backend protocol.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Operation {
    Capabilities,
    Download,
    Prepare,
    Backup,
    Boot,
}

impl Operation {
    pub fn name(self) -> &'static str {
        match self {
            Self::Capabilities => "capabilities",
            Self::Download => "download-parts",
            Self::Prepare => "prepare",
            Self::Backup => "backup",
            Self::Boot => "boot",
        }
    }
}
