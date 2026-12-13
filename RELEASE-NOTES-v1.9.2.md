# Avelo v1.9.2

Secure, flexible, lightweight autonomous remote agent.

Precision and adaptation release: layered detection, OCR text click,
a simpler menu, and clear permission names.

## Highlights

- Layered detection in order: browser CDP, UI tree, OCR text,
  then region screenshot. Every result reports the path used
  and the attempts per layer.
- OCR text click with built in Windows.Media.Ocr.
  Offline, with no separate installer and no model download.
  Duplicate candidates are refused, and a word inside a longer
  phrase is not clicked. The agent does not guess.
- Browser CDP on localhost for Chrome and Edge.
  Avelo opens no public port and does not change how the
  browser is opened.
- Region hash and wait for screen change, for verification
  without repeated full screenshots.
- Guide with automatic readiness checks.
  When every check passes, Guide shows Ready to set.
- Easy Mode as the default menu. Advanced Mode adds Logs,
  Permission Settings, Permission Requests, and Rotate Token.
  Items 1 to 5 are the same in both modes. Exit is always last.
- Access Level at pairing: Full Access, Control, View Only,
  and Log Only. This decides who may do what.
- Permission Type: Strict, Balanced, and Free.
  This decides when Avelo asks first. Balanced is the default.
- Interface language choice: English or Indonesia,
  saved locally in the menu under Language / Bahasa.
- Pairing code and countdown timer in a clear table, both in bold.
  The timer stops when the code is used, expires, or a key is pressed.
- Bright green RUNNING and bright red STOPPED status.
  Guide results in bold green, yellow, and red.
  `NO_COLOR` is respected.
- Short planet logo splash in the center of the terminal,
  then a small logo stays in the menu with a transparent background.
- MCP adapter gains `avelo_find_smart` and `avelo_click_smart`.
- Apache License 2.0 included. Copyright 2026 Yudha Pratama.

## Benchmarks

Measured on real Windows laptops, 13 December 2026:

- OCR text click on Yudha's laptop: 10 of 10 targets on the first
  attempt, OCR language en-GB, including the Video tab instead of
  Video singkat. Guide showed all checks OK and Ready to set.
  Earlier runs scored 8 of 10, then 9 of 10, before the final fixes.
  The first run on Pasha's laptop scored 5 of 10 and drove those fixes.
- Brutal benchmark on Yudha's laptop, a different flow across
  Explorer, Chrome, and Firefox: 13 of 15 visible OCR text clicks
  on the first attempt. The misses were the short word Yes,
  not found, and a second View read as part of a phrase.
  The run stopped early when the service restarted, so Settings,
  Control Panel, Notepad, Calculator, and a clean session release
  were not tested in that run.

## Upgrade Notes

- Unzip to a new folder, or replace the old folder after Exit.
  Stop the old agent first. Exit stops Avelo.
- Older pairings without a role keep Control with full scope.
  Pair again to set a narrower Access Level.
- Permission Type, permanent permissions, menu mode, and language
  choice are stored locally in the Avelo folder.
  Keep those files private. Never commit them.
- Internal API and log keys are unchanged:
  `owner`, `operator`, `viewer`, and `auditor` for roles,
  and `strict`, `balanced`, and `free` for Permission Type.

## Known Limits

- OCR needs a Windows OCR language pack for the profile language.
  Without it, the OCR endpoints answer `501` with a clear reason.
- Windows OCR gives no confidence score, so `confidence` is `null`.
- CDP only works when the owner opened Chrome or Edge with remote
  debugging on localhost. Never expose the CDP port.
- XAML, Electron, and canvas applications may not be fully visible
  in the UI tree. OCR and region screenshot are the fallback paths.

## Asset

`Avelo-v1.9.2.zip`

No installer. Unzip, double click `Start.bat`, click Yes on the
UAC prompt, choose `1. Start`, check Guide for Ready to set,
then choose `4. Pairing`.

Full detail: [README.md](README.md), [API.md](API.md),
[CHANGELOG.md](CHANGELOG.md), and [SECURITY.md](SECURITY.md).
Indonesian readme: [README.id.md](README.id.md).

## License

Apache License 2.0. See [LICENSE](LICENSE).
