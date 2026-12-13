# File Explorer Playbook

Version 1.0.0. Application: File Explorer.

This playbook lives in the GitHub repo under `Playbook/03-File-Explorer/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

explorer, file explorer, folder, file, cari file, find file, dokumen, document, download folder, sort files, urutkan file, rename file

## Steps

1. Open the exact folder path. Element: Address bar. Detection: direct. Evidence: Address bar shows the target path
2. Search by file name when the path is unknown. Element: Search box. Detection: ui_tree. Evidence: Result list shows the file name
3. Sort or change view only when asked. Element: View menu. Detection: ui_tree. Evidence: Column order or view mode changes on screen
4. Verify the target file or folder is visible. Element: File name in list. Detection: ocr. Evidence: OCR or UI tree reads the target name

## Workflows

- Find a file by name: Open the likely folder or This PC; Search the exact file name; Verify the result name and folder. Evidence: File name in results; Address bar path
- Sort and view a folder: Open the exact folder path; Sort by the requested column; Verify the first items match the order. Evidence: Column header arrow; Item order on screen

## Success Evidence

- Address bar path
- Target name visible in the list

## Safety

Do not delete or move files from Explorer without explicit approval.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
