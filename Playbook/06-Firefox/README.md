# Mozilla Firefox Playbook

Version 1.0.0. Application: Mozilla Firefox.

This playbook lives in the GitHub repo under `Playbook/06-Firefox/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

firefox, mozilla, browser firefox, tab firefox, gambar, video tab

## Steps

1. Open Firefox or reuse the running window. Element: Firefox window. Detection: ui_tree. Evidence: Window title ends with Mozilla Firefox
2. Type the address or search in the address bar. Element: Address bar. Detection: ui_tree. Evidence: Tab title shows the target page
3. Use exact standalone tab words for search tabs. Element: Tab word such as Video or Gambar. Detection: ocr. Evidence: Clicked tab is highlighted, not a longer phrase
4. Verify page text after the action. Element: Result heading or text. Detection: ocr. Evidence: OCR reads the expected text

## Workflows

- Search with exact tabs: Search from the address bar; Click the standalone tab word, never a longer phrase; Verify the results page. Evidence: Highlighted tab; Result text
- Open a result page: Find the result text with OCR; Click only an unambiguous candidate; Verify the page heading. Evidence: Page heading text

## Success Evidence

- Tab title
- Expected page text

## Safety

A word inside a longer phrase is not the tab. Refuse ambiguous OCR clicks.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
