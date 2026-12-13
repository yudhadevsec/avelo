# Generic Installer Playbook

Version 1.0.0. Application: Generic Installer.

This playbook lives in the GitHub repo under `Playbook/08-Installer/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

installer, install, instal, pasang aplikasi, setup, install aplikasi, uninstall aplikasi, msi, exe setup

## Steps

1. Confirm the installer name and source with the owner. Element: Installer file name. Detection: direct. Evidence: Owner approval recorded before launch
2. Stop at the UAC prompt for the owner. Element: UAC Yes button. Detection: ocr. Evidence: Owner clicks Yes, agent never approves UAC
3. Follow Next, accept terms only as approved, then Install. Element: Next and Install buttons. Detection: ui_tree. Evidence: Progress bar or installing text appears
4. Finish the wizard and close extra offers. Element: Finish button. Detection: ui_tree. Evidence: Wizard closes
5. Launch or locate the installed app to prove success. Element: App window or Start menu entry. Detection: ocr. Evidence: App name or version is visible

## Workflows

- Install an approved app: Confirm installer name and source; Owner approves UAC; Follow the wizard, decline bundled offers; Launch the installed app to prove success. Evidence: Finish page; App window or version
- Verify an installation: Find the app in Start menu or Programs and Features; Read name and version. Evidence: App name and version

## Success Evidence

- Finish page
- Installed app opens or is listed

## Safety

Decline bundled offers. Never accept terms the owner has not approved.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
