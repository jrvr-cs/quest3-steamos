# Quest1-SteamOS UI migration

Source: https://github.com/nicolas-riera/Quest1-SteamOS
Upstream revision: 9be59a28d63cc0a4d0ce38830cd5f2e3b5757281
Imported from the local /mnt/E/Quest1-SteamOS checkout.
License: MIT (full text in LICENSE).
Copyright (c) 2026 Quest1-SteamOS contributors

Imported material:
- ui/: theme, widgets, icons, app/view contract, setup and management pages.
- src/adb.rs: read-only ADB inventory adapted from engine/tools.rs and engine/scan.rs.
- lang/en.json: English UI catalogue.
- assets/fonts/: Figtree and JetBrains Mono, with their original OFL notices.
- build.rs: catalogue discovery and Slint compilation, adapted from upstream.
- licences.py and build.sh: adapted from upstream's dependency-notice and packaging approach.

Local changes:
- Quest3-SteamOS branding and explicit preview copy, detecting both Quest 3 and Quest 3S
  (the Quest 3S is for developers only).
- Page picker and license dialog with Slint's AboutSlint attribution widget.
- All shared animation durations honor the reduced-motion preference.
- English is the initial catalogue; build-time discovery and English fallback are retained.
- Headset illustration uses the upstream generic SVG instead of Meta's product photo.
- Welcome illustration replaces the original film with the same generic headset SVG.
- Rust UI controller, command-line page selection, and headless gallery.
- Live ADB detection with long-list metadata, background polling and stable device selection.
- Root and bootloader-unlock checks each read one fixed, read-only shell command
  (`su -c id`, `getprop ro.boot.flash.locked`); no firmware-build allowlist.
- Normal launches use live detection; --preview retains the sample-data gallery.
- Native desktop packaging includes Android platform-tools and this project's
  Python backend for setup, backup and Quest 3 RAM boot.

The original Quest1 installer engine, proprietary headset photo, boot animation,
audio, game artwork and firmware are excluded. The app does not perform a
permanent installation or restore backups.
