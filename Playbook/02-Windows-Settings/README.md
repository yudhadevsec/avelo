# Windows Settings Playbook

Version 1.0.0. Application: Windows Settings.

This playbook lives in the GitHub repo under `Playbook/02-Windows-Settings/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

settings, pengaturan, windows settings, wifi, wi-fi, bluetooth, display, brightness, kecerahan, sound, suara, network settings, update windows, windows update, printer

## Steps

1. Open the exact Settings page when known. Element: Settings page title. Detection: direct. Evidence: Page title matches the target setting
2. Search the setting name otherwise. Element: Find a setting box. Detection: ui_tree. Evidence: Search results show the setting
3. Change only the requested option. Element: Toggle or option control. Detection: ui_tree. Evidence: Control state shows the new value
4. Read the value back before reporting done. Element: Option value text. Detection: ocr. Evidence: Screenshot or OCR shows the new value

## Workflows

- Change a setting and read it back: Open the exact ms-settings page; Change only the requested option; Read the new value on screen. Evidence: Page title; New value visible
- Check Windows Update status: Open ms-settings:windowsupdate; Read the status text, do not install without approval. Evidence: Status text on screen

## Success Evidence

- Page title
- New option value on screen

## Safety

Account, security, and network changes need owner approval first.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
