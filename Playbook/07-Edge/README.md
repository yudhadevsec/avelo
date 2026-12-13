# Microsoft Edge Playbook

Version 1.0.0. Application: Microsoft Edge.

This playbook lives in the GitHub repo under `Playbook/07-Edge/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

edge, microsoft edge, browser edge, bing

## Steps

1. Open Edge or reuse the running window. Element: Edge window. Detection: ui_tree. Evidence: Window title ends with Microsoft Edge
2. Type the address or search in the address bar. Element: Address bar. Detection: cdp. Evidence: Tab title or URL shows the target
3. Find page elements through CDP first, then UI tree, then OCR. Element: Target text or button. Detection: cdp. Evidence: Element text matches the target
4. Verify page text after the action. Element: Result heading or text. Detection: ocr. Evidence: OCR or CDP reads the expected text

## Workflows

- Search and open a result: Navigate with the address bar; Find the result through CDP, UI tree, then OCR; Verify the page heading. Evidence: Tab title; Page heading text
- Handle first run dialogs: Stop at account or import prompts; Let the owner decide, then continue. Evidence: Owner decision recorded

## Success Evidence

- Tab title or URL
- Expected page text

## Safety

CDP is localhost only. First run dialogs belong to the owner.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
