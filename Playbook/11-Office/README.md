# Office Kit Playbook

Version 1.0.0. Application: Documents and Downloads. Tier: pro.

This playbook lives in the GitHub repo under `Playbook/11-Office/`.
Avelo 1.9.6 downloads it on demand from `Playbook/catalog.json`,
verifies its SHA256 hash, and caches it locally. No new zip needed.

## Task Keywords

rapikan downloads, rapikan folder download, organize downloads, buat laporan, laporan dari template, report template, rangkum dokumen, ringkas dokumen, summarize document, cari dokumen, find document, arsip dokumen

## Steps

1. List files in the target folder grouped by type and age, read-only. Element: Folder inventory output. Detection: direct. Evidence: File counts per type are listed
2. Show the tidy plan and ask owner confirmation before moving any file. Element: Owner confirmation. Detection: ui_tree. Evidence: Owner approved the exact move plan
3. Move approved files into type subfolders, delete nothing. Element: Subfolder contents. Detection: direct. Evidence: Moved files are listed in their new subfolders
4. Open the owner template document and fill only the fields the owner gave. Element: Template document. Detection: ui_tree. Evidence: Filled fields are visible in the document
5. Find the requested document, read it, and summarize with source file name. Element: Document text. Detection: direct. Evidence: Summary cites the source file name
6. Verify final folder or document state before reporting done. Element: Folder or document state. Detection: direct. Evidence: Final listing or saved document path proves the result

## Workflows

- Tidy Downloads by file type: Inventory Downloads by extension; Show plan and wait for owner confirmation; Move files into type subfolders; List the result. Evidence: Before and after folder listings; No file deleted
- Create a report from a template: Open the template; Fill owner-provided fields; Save with a clear name; Report the saved path. Evidence: Saved document path
- Find and summarize a document: Search by name or keyword; Read the document; Summarize with source name. Evidence: Summary with source file name

## Success Evidence

- Before and after listings
- Saved document path or summary with source
- No file deleted

## Safety

Never delete files. Moving files and overwriting documents need explicit owner confirmation first.
