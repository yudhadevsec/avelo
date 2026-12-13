# Control Panel Playbook

Version 1.0.0. Application: Control Panel.

This playbook lives in the GitHub repo under `Playbook/04-Control-Panel/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

control panel, control, uninstall, program and features, programs and features, device manager, power options, user accounts, firewall settings

## Steps

1. Open Control Panel or the exact applet. Element: Control Panel window. Detection: direct. Evidence: Window title matches the applet
2. Open the requested category. Element: Category link. Detection: ui_tree. Evidence: Category page title appears
3. Change only the requested option. Element: Option control. Detection: ui_tree. Evidence: Control state shows the new value
4. Apply and read the result back. Element: OK or Apply button. Detection: ocr. Evidence: Dialog closes or value text confirms the change

## Workflows

- Open an exact applet: Open the applet directly, for example control appwiz.cpl; Verify the window title. Evidence: Applet window title
- Review installed programs: Open Programs and Features; Read the program list, uninstall only with approval. Evidence: Program name and version

## Success Evidence

- Applet window title
- Applied value on screen

## Safety

Prefer Settings pages when Windows offers both. Do not uninstall from here without approval.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
