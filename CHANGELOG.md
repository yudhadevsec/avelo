# Changelog

## 1.9.2

Precision and adaptation. Layered detection in order:
browser CDP, UI tree, OCR text, region screenshot.
Every result reports the path used.

### New

- OCR text click with built in Windows.Media.Ocr through
  PowerShell and WinRT. Offline, with no separate installer
  and no model download. The language follows the Windows
  user profile. `POST /ui/find-text` and `POST /ui/click-text` work.
  The result contains text, screen coordinates, region, and candidates.
  Windows OCR gives no confidence score, so `confidence` is always `null`.
  Duplicate candidates are refused. Choose `occurrence` or narrow
  the region. If OCR is unavailable, the endpoint answers `501`
  with a clear reason and does not guess.
- Deeper browser UI tree. Chrome, Edge, Firefox, and similar browser
  titles are read to depth 12 and 2000 elements.
  A shallow tree without page elements is tried deeper first
  before falling back to Win32.
- `POST /detect/find` and `POST /detect/click`: find and click in
  order through CDP, UI tree, then OCR.
  The response carries `path` and the `attempts` of each layer.
  New batch actions: `find_text`, `click_text`,
  `find_smart`, and `click_smart`.
- Browser CDP on localhost: `GET /browser/cdp` and
  `POST /browser/elements`. Detects Chrome and Edge with remote
  debugging on common local ports, and reads tabs and page elements.
  Localhost only. It opens no public port.
  If CDP is not active, the response gives the steps to enable it.
  Avelo does not change how the user opens the browser.
- Screen change detection: `POST /screen/hash` and
  `POST /screen/wait-change` for region hash and waiting for a change
  without repeated full screenshots.
- Guide in the menu and `agentctl guide` in the CLI: automatic checks
  for administrator rights, Tailscale, address and port, the running
  agent, firewall, pairing, Access Level, Permission Type,
  OCR readiness, and UI tree readiness. Each check shows pass or not
  yet, with the fix. When every check passes, Guide shows Ready to set.
- Easy Mode as the default for a simple, fast menu. Advanced Mode
  shows Logs, Permission Settings, Permission Requests, and
  Rotate Token. Items 1 to 5 are the same in both modes.
  Exit is always last. The chosen mode is saved locally.
  Permission Requests also appears in Easy Mode while a request waits.
- Interface language choice: English or Indonesia, in the menu under
  Language / Bahasa. The choice is saved locally in `language.txt`.
  `AVELO_LANGUAGE=en` or `AVELO_LANGUAGE=id` overrides it.
  Without a saved choice, Avelo follows the system language,
  then defaults to Indonesia.
- Access Level at pairing decides who may do what:
  Full Access, Control, View Only, and Log Only.
  Permission Type decides when Avelo asks first:
  Strict, Balanced, and Free. Internal API and log keys are unchanged.
- Pairing code and countdown timer in a clear Unicode table,
  with an ASCII fallback for older terminal encodings.
  Code and timer are bold. The timer stops when the code is used,
  expires, or a key is pressed, then returns to the menu.
- Bright green RUNNING and bright red STOPPED status in the menu,
  with ANSI true color. `NO_COLOR` is respected.
- Guide colors in bold: `[OK]` and Ready to set in bright green,
  warnings in yellow, failed checks in bright red.
- Planet logo splash in the center of the terminal for 2 seconds,
  then it disappears cleanly through the alternate screen.
  Only the small menu logo stays. Its background is transparent
  and follows the terminal color. The menu panel animates lightly
  once, then stays static. Any key skips the splash.
  Disable it with `AVELO_NO_ANIMATION=1`.
- MCP adapter gains `avelo_find_smart` and `avelo_click_smart`.
  The client helper gains detect, browser, and screen hash.
- Apache License 2.0 included in the package.
  Copyright 2026 Yudha Pratama.

### Fixed Before Release

From real Windows tests on Pasha's and Yudha's laptops:

- Windows OCR fixed. The image is sent as base64 through stdin and
  read from an InMemoryRandomAccessStream, with no temporary file path.
  StorageFile from a path failed on real Windows for temporary
  screenshot files. WinRT async results are awaited with GetAwaiter,
  so the real exception is not hidden behind an AggregateException.
  PowerShell runs STA. The OCR language falls back to an installed
  language when the profile has no OCR pack yet. The bitmap is
  converted to Bgra8 when needed. CLIXML and progress output are
  cleaned from error messages.
- Region hash and the text endpoints accept both a nested region and
  flat `x`, `y`, `width`, and `height`. The flat form was ignored
  before, so the hash was always the full screen.
- OCR precision from the 5 of 10 benchmark on Pasha's laptop:
  line and word candidates in the same place are deduplicated,
  short words are enlarged up to 3x, a large screen is split into
  overlapping tiles when single image OCR fails, one tile error does
  not fail all tiles, and contrast then inverted variants are tried
  when the result is empty.
  Candidates in different places are still refused as ambiguity.
- Sharper planet animation and a menu with no blank screens:
  direct ANSI clear, no Enter pause after saving, cached status and
  Tailscale data, and short menu timeouts.
- OCR from the 8 of 10 benchmark on Yudha's laptop: an exact
  standalone word wins over a longer phrase, a one letter fuzzy
  fallback covers small tabs such as Gambar, and en-GB was added.
- Menu, Guide, Permission Settings, and Permission Requests
  capitalization tidied.
- OCR from the 9 of 10 benchmark on Yudha's laptop: control
  characters from dense Google Gambar page OCR are cleaned before
  JSON parsing, in both PowerShell and Python, and a tile that fails
  to parse does not fail all tiles. A standalone word is told apart
  from a word inside a phrase by the word gap, so the Video tab wins
  over Video singkat. The top tab region is searched again with
  upscale when the standalone element is not read yet.
  A single word query that only appears inside a phrase is not
  clicked. It fails honestly instead of clicking the wrong target.
- Menu language made clean and simple, with no over explanation.
  Permission Type replaces the older wording, with no long explanation
  in the main menu.

### Verified

- OCR text click on Yudha's laptop, 13 December 2026:
  10 of 10 targets on the first attempt, OCR language en-GB,
  including the Video tab instead of Video singkat.
  Guide showed all checks OK and Ready to set.
- Brutal benchmark on Yudha's laptop, a different flow:
  13 of 15 visible OCR text clicks on the first attempt.
  The run stopped early when the service restarted, so Settings,
  Control Panel, Notepad, Calculator, and a clean session release
  were not tested in that run.
- Pairing, the Unicode pairing table, Full Access, bright green
  RUNNING, the small menu logo, and tidy Advanced Mode were seen
  working on Yudha's laptop.
- Automated tests pass on Linux.

## 1.9.1

Access Level roles and Permission Type in the menu.

### New

- Client token roles: `owner`, `operator`, `viewer`, and `auditor`,
  shown to the user as Full Access, Control, View Only, and Log Only.
  Pairing can set the role.
  Older tokens without a role keep operator with full scope,
  so they do not break.
- View Only: status and screenshot only.
  Log Only: status, audit log, and task reports only.
  Control: GUI and shell, within scope.
  Full Access: everything, including permission settings and tokens.
- Permission Type stored locally in `permissions.json`:
  `strict`, `balanced` as the default, and `free`.
  Strict asks for approval on yellow and red, and Always allow
  is unavailable.
  Balanced frees green, asks on yellow, and blocks red.
  Free frees actions within scope, and red stays blocked.
- Permission requests appear in the owner's menu:
  task, action, requester, role, and time left.
  Choices: Allow this once, Always allow while Avelo runs,
  Always allow also after Avelo restarts, and Deny.
- Always allow while Avelo runs applies to that role and action type
  while the agent runs.
  Always allow also after Avelo restarts is stored permanently
  until revoked.
- Permission Settings menu: choose the Permission Type, see permanent
  permissions, revoke one or all, clear session permissions,
  and see client token roles.
- Direct control actions by an operator follow the Permission Type.
  When approval is needed, the `403` response carries `approval_id`.
  After Allow this once, retry the same action once.
- `GET /settings` is for owner or an admin token only.
  Changing the type and revoking permissions only works from loopback
  with the master token or from the local menu, not from a remote client.
- Every approval decision and settings change goes to the audit log.
  No one can approve their own request.
  Approval expiry still applies.

### Not Yet

- OCR text click. The endpoint answered `501` honestly
  and did not guess a text position. Added in 1.9.2.

## 1.9.0

The product was renamed to Avelo.
Previous name: Agent Remote Controller.
Repo: `avelo`.

### New

- `drag_path` batch action: stepped drag through waypoints,
  with duration and hold pauses. The mouse button is always released.
- Region screenshot: `GET /screenshot?x=0&y=300&width=1280&height=500`.
  Response headers carry the region and the full screen size.
- Per action metrics in batch results and task reports:
  count, time, retries, and failures per action type.
- Resumable task items: status per item, evidence required for a
  `done` item, and a resume point in the item summary.
- Per action retry limited to 2 attempts.
- MCP adapter `avelo_mcp.py`: status, claim, release, screenshot,
  batch, and shell through MCP stdio.
- Client helper gains `screenshot_region`, `shell`, and task item helpers.
- Client token read from `AVELO_TOKEN`.
  `AGENT_REMOTE_TOKEN` is still accepted.

### Not Yet

- OCR text click. There was no offline OCR engine without a separate
  installer in this bundle. `/ui/find-text` and `/ui/click-text`
  answered `501`. Added in 1.9.2.

Security was the same as 1.8.2: pairing, scoped tokens, policy,
approval, verifier, watchdog cleanup, and hidden shell windows.

## 1.8.2

- Stop and Exit clean up the watchdog and agent that belong to this
  folder. The folder can be deleted after Exit.

## 1.8.1

- Windows helpers run hidden, with no repeated console windows.
- The success endpoint accepts the aliases `message` and `detail`.

## 1.8.0

- Task queue, green yellow red policy, approval, checkpoint,
  watchdog, verifier, automatic reports, scoped tokens, device rules.

## 1.7.0

- Live view WebSocket, batch actions, accessibility tree,
  UI wait, Python client helper.

## 1.6.0

- First CLI version. Menu: Start, Status, Stop, Pairing, Logs,
  Rotate Token, Exit. The Python runtime is bundled in the zip.
