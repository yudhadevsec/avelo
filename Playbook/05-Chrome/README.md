# Google Chrome Playbook

Version 1.0.0. Application: Google Chrome.

This playbook lives in the GitHub repo under `Playbook/05-Chrome/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

chrome, google chrome, browser chrome, google search, cari di google, tab chrome

## Steps

1. Open Chrome or reuse the running window. Element: Chrome window. Detection: ui_tree. Evidence: Window title ends with Google Chrome
2. Type the address or search in the address bar. Element: Address bar. Detection: cdp. Evidence: Tab title or URL shows the target
3. Find page elements through CDP first, then UI tree, then OCR. Element: Target text or button. Detection: cdp. Evidence: Element text matches the target
4. Verify page text after the action. Element: Result heading or text. Detection: ocr. Evidence: OCR or CDP reads the expected text

## Workflows

- Search and open a result: Navigate with the address bar; Find the result through CDP, UI tree, then OCR; Open it and verify the page heading. Evidence: Tab title; Page heading text
- Work with tabs: List tabs through CDP when active; Switch to the exact tab title. Evidence: Active tab title

## Success Evidence

- Tab title or URL
- Expected page text

## Safety

CDP is localhost only. Never solve a captcha. Stop and report it.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
