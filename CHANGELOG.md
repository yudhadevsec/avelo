# Changelog

## 1.9.7

- Performance upgrade with safety invariants kept. Ref cache
  only speeds revalidation: fingerprint, bounds, window,
  elevated, occluded, and settle are checked on fresh data
  before any click. No blind optimistic click.
- Targeted revalidation runs on the same foreground UI
  Automation tree as the snapshot, with strict identity
  matching. Early Windows builds searched a window-title
  tree that fell back to Win32, missed XAML elements, and
  never succeeded: the success counter stayed at 0, clicks
  first failed 10 of 10 with 409 stale_ref and zero clicks,
  then passed 10 of 10 only through full-snapshot fallback
  at median client act 3,884 ms including proxy overhead.
  After the fix, real Windows clicks passed 10/10 with
  counter targeted_revalidate_success 11 (10 clicks plus
  1 set_text), failed 0, full_detect 0.
- Honest timing: median server act 1,820 ms, p95 2,125 ms,
  range 1,468 to 2,219 ms. That is well above a 150 ms
  target, because the total includes fresh UI Automation
  revalidation and synchronous settle checks. The earlier
  3,884 ms figure was client-side including proxy, so the
  two numbers are not a pure speedup ratio.
- Adaptive settle, parallel CDP and UI tree detection with
  OCR fallback, UI tree cache with frame-diff invalidation,
  async audit queue with flush on shutdown and emergency
  stop, and `GET /metrics/latency`.
- Doctor grows from 14 to 15 checks. Doctor 15/15,
  stale_ref with zero clicks, and a clean audit were proven
  on Windows earlier on 17 December 2026, before the
  targeted fix, and were not repeated in the final targeted
  session. Delta reads stayed at 711 to 752 B across 1.9.7
  sessions against 722 B in 1.9.6, so no delta size claim.
- Flags: `AVELO_OPTIMISTIC`, `AVELO_ADAPTIVE_SETTLE`,
  `AVELO_PARALLEL_DETECT`, `AVELO_TREE_CACHE`,
  `AVELO_ASYNC_AUDIT`. Permission decisions are never cached.
  Only clients.json parsing is cached by mtime and size;
  HMAC, nonce, RBAC, and Permission Type run per request.
- Test suite: 374 passed, up from 358 in 1.9.6.
  Benchmark chart: `assets/avelo-performance-v197.png`.

## 1.9.6

- Download Patch menu for every user, no dev_mode needed.
  Official patches come from the GitHub prerelease channel
  between stable releases, SHA256 verified, owner confirms
  before download and install, staged in place in the same
  folder. A patch that is not newer than the installed one
  reports already up to date instead of reinstalling.

- Playbook Kits: Cybersecurity, DevOps, and Office kits in
  `Playbook/09-Cybersecurity`, `Playbook/10-DevOps`, and
  `Playbook/11-Office`, marked `tier: pro` in the catalog.
  Existing 1.9.6 installs download them on demand through
  the daily catalog refresh, no new zip needed. The client
  does not enforce the tier yet; server-side gating comes
  with the licence server.

- In-place updates in one folder. Stable updates, version
  switch, and patches stage into a hidden
  `.avelo-update` folder inside the current install. Stop
  Avelo, close the menu, and reopen `Start.bat` in the same
  folder to apply before the agent starts. No new version
  folder. Config, license, salt, pairing, token, audit, and
  owner playbooks are never overwritten. The previous version
  is one backup zip at `.avelo-update/backup.zip`, replaced
  each update. A failed apply restores it and cleans staging.
  Locked files are renamed aside as `.avelo-old`.

Live state and layered recognition. The agent reads screen
structure first. Screenshot is the last path, not the first.

- Snapshot schema `avelo.live_state/1`: active window,
  elements with ref, role, name, automation id, bounds,
  enabled, visible, action patterns, source, focus,
  changed regions, and settle status. Password field
  values are never read into a snapshot.
- Delta since a snapshot: added, removed, and changed
  elements, focus change, and window change. Small changes
  send a small payload.
- Element refs are per snapshot with a stable fingerprint.
  Actions carry `snapshot_id` and `ref` and are revalidated
  before they run. Changed elements stop as `stale_ref`,
  admin windows as `blocked_elevated`, moving screens as
  `not_settled`, and duplicate candidates as `ambiguous`.
  No blind clicks.
- Frame diff by tile hash, changed regions, OCR only on
  changed regions, and wait settle with a quiet window and
  a clear timeout.
- Structured actions on refs: click, right click, double
  click, set text with read back verification, select,
  toggle, scroll to element, and focus. Batch steps keep
  the verifier. Access Level, Permission Type, approval,
  emergency stop, allowlist, and audit still apply.
- CDP Accessibility is opt-in only, for a browser launched
  or enabled by the owner: loopback, random port, isolated
  profile. Web element refs die on navigation. Bounds come
  from one DOMSnapshot call, clicks use Input CDP in
  viewport coordinates after scrollIntoView, and `scroll`
  proves the page position changed. Zero bounds means no
  click. Iframe contents are not read yet.
- Set-of-Mark numbers structured elements on demand.
- Agent state in one language for popup, dashboard, API,
  and MCP: connecting, idle, working, waiting_approval,
  done, failed. A fresh heartbeat description is not
  overwritten by an automatic action label.
- API: `GET /state`, `POST /state/act`, `POST /state/wait`,
  `GET /agent-state`. Live state is Pro Plan and Team Plan.
  Free Plan gets `402` and basic remote keeps working.
  CLI: `agentctl state`, `state-act`, `state-wait`,
  `agent-state`. MCP resource `avelo://state/current` and
  tools `observe`, `act`, `wait_for`.

Security menu in Easy Mode and Advanced Mode.

- Strict: full prompt injection filter. Screen text is
  always data, not instructions.
- Balanced: basic filter with a warning when screen text
  looks like an instruction. This is the default.
- Free: no Avelo content filter. Pro Plan and Team Plan
  only, with a risk warning screen and explicit
  confirmation. Full Access plus Free gets the strongest
  warning.
- The mode is stored in the local profile outside the
  install folder, so it survives updates. Dropping to
  Free Plan while in Free mode returns to Balanced
  automatically. A Team admin can lock a member mode with
  `team_lock_security_mode` in the profile.
- The active mode shows in the menu header, the owner
  dashboard, and the agent status popup while Free.
  Free is bright red and bold.
- API: `GET /security-mode` and owner loopback only
  `POST /security-mode`. CLI: `agentctl security-mode`.
  Mode changes are written to the audit log.
- Secret redaction, audit log, emergency stop, Access
  Level, and Permission Type cannot be turned off in any
  mode. Free mode does not raise permissions by itself.

Crypto hardening.

- Tailnet requests are signed with HMAC-SHA256 over method,
  path, timestamp, nonce, and body hash. The official client
  and MCP adapter never send the token on the wire. Bearer is
  loopback owner CLI only. Changed body, stale timestamp, and
  nonce replay return 401 and are audited without secret values.
  Pairing redeem stays unsigned, the client has no token yet.
  Older client records keep working signed. Pair again after
  upgrading so the signing key is stored DPAPI-encrypted
  instead of matching the old stored hash.
- Windows DPAPI encrypts the licence file, master token, and
  device salt for the owner account. Plain older files migrate
  on first read. Outside Windows the fallback is a
  permission-restricted plain file and Doctor says so.
- Core file integrity is checked at start and in Doctor.
  A modified build shows in the menu and audit, and Pro
  features, live state, and Free security mode are held until
  the official package is reinstalled. Basic owner remote,
  Stop, and Exit keep working.
- Doctor adds request signing, DPAPI, integrity, and
  transport checks.
- Honest limits: signing is not payload encryption, that
  still comes from Tailscale WireGuard. No Authenticode yet.
  Python source stays readable, reverse engineering is still
  easy, and Pro defence stays on the licence server.

## 1.9.5

Team and Pro features. Check for Updates from v1.9.4 offers
this version.

- Agent status is a small box popup at the top center, not
  a notch: small Avelo logo on the left (dynamic agent
  logos come in 2.0), agent name and a short live activity
  line that follows what the agent is doing in real time
  (clicking, typing, screenshot, command, or a short note
  the agent sends), and a row of loading squares filling
  one by one. It appears with a short slide and fade,
  shows a check with green squares when done, then closes
  itself. It can be dragged; near the top it snaps back to
  the center, and the place is remembered in the profile.
  It can be turned off in the profile.
- The main menu is grouped under categories (Main,
  Permissions and Work, Account and System, More in
  Advanced Mode) so items 1-23 are easy to manage. Choice
  numbers are unchanged and the redraw still fits one
  screen.
- The Avelo planet GIF ships in the package again and is
  used for the splash and the menu logo, not ASCII fallback.
- Menu sessions redraw in place instead of printing longer
  and longer down the screen. Long output that needs reading
  (logs, audit) still shows in full and waits for Enter.
  AVELO_NO_REDRAW=1 restores scrollback printing.
- Help and Doctor are paged by whole entries, so warnings
  are never split across pages and the last page footer and
  prompt say Enter or 0 to go back. Doctor shows its full
  result as a submenu instead of a truncated summary.
- Splash and menu logo render from the GIF as clean pixel
  blocks using only characters that exist in Windows
  console fonts (space, upper half, lower half, full block),
  panel 52 columns, with a lifted planet shadow and a tidy
  quantized palette. No question-mark boxes.
- RAM is labelled by process: Doctor shows the menu process,
  dashboard and API show the agent process. The numbers
  differ because they are different processes.


- Doctor: one readiness check in Advanced Mode,
  `agentctl doctor`, and `GET /doctor`. Licence, OCR,
  Tailscale, permissions, emergency stop, allowlist, and
  local MCP in one place.
- Emergency stop: Advanced Mode menu, `agentctl
  emergency-stop`, `POST /emergency-stop`, and the Windows
  hotkey Ctrl+Alt+Shift+E. Remote control is refused with
  423 until the owner clears it on this laptop. Read status
  stays available.
- Emergency stop state now syncs between menu and agent
  through the flag file, and the menu header shows a red
  EMERGENCY STOP ACTIVE line while control is refused.
- Doctor allowlist folder count uses the effective file
  roots, matching the file_roots check.
- File transfer stays inside allowed folders only, 50 MB
  upload limit, audit, and upload returns SHA256.
- Set-of-Mark: `POST /ui/marks` numbers visible UI
  elements, batch `click_mark` picks a number instead of
  guessing coordinates. Pro layered detection.
- Wait: `wait_text` batch action plus the existing
  `wait_ui` and screen wait. Batch steps can carry
  `verify: {text_contains, keys}` and fail honestly.
- Background jobs: `POST /jobs/batch`, `GET /jobs`,
  `GET /jobs/{id}`, `POST /jobs/{id}/cancel`. Jobs keep
  running after the chat closes while Avelo runs. Pro.
- Approval can use a native Windows Yes/No dialog:
  `agentctl approve ID --native`. No dialog means no
  silent approval, the menu remains the fallback.
- Allowlist: optional `allowed_apps`, `allowed_commands`,
  `allowed_domains`, `allowed_tools` in config.json, and
  `AVELO_ALLOWED_TOOLS` for MCP. Empty means not set yet.
- Prompt injection guard: OCR and Set-of-Mark results
  carry `untrusted_content`. Screen and web text is data,
  not instructions. `POST /guard/scan` checks any text.
- Local MCP adds `avelo_doctor`, `avelo_marks`,
  `avelo_guard_scan`, and `avelo_job_batch`.
- Pro Trial client: License menu option 4 and
  `agentctl license trial --email`. The server decides,
  one trial per device and email, no local timer. If the
  server has no trial endpoint yet, the client says so
  honestly with `trial_unavailable`.

- Team one key per member, client ready: team name, member
  name, seat, and seats used and total from the license
  server show in the License menu and `agentctl license
  status`, English and Indonesia. No fake seat is shown
  when the server sends no team fields.
- Shared team playbooks in `team-playbooks/`, or
  `AVELO_TEAM_PLAYBOOKS` pointed at a shared folder. Share
  from the Playbooks menu, `agentctl playbooks --share ID`,
  or `POST /playbooks/team/share`. List with
  `agentctl playbooks --team` or `GET /playbooks/team`.
  Team playbooks join list, select, and ensure after custom
  playbooks and before the core catalog. Free and Pro do
  not see them. Label is ★ TEAM bright orange and
  disappears once active.
- Multi laptop dashboard summary: this laptop with version
  and Account tier, connected clients, and a short
  connected count, English and Indonesia.
- Audit report in Advanced Mode, `agentctl audit-report`,
  and `GET /audit/report`: Markdown summary of actions,
  results, and agents. Secret values never enter it.
- License menu Pro and Team locked features have separate
  headings. Grouped star masking with automatic strips
  stays as in v1.9.4.
- Release workflow keeps LF line endings before checkout,
  so the playbook catalog hash check passes on Windows.
- Update installs preserve `team-playbooks/` too.
- Full Access runs without approval in every Permission
  Type. Choosing it at pairing shows a risk warning in
  English and Indonesia and asks [y/N]. Help and License
  show the same warning.
- Always allow carries a risk warning in Permission
  Requests, the dashboard, Help, and License: it skips
  approval for that kind of action next time, and the
  permanent choice survives restarts.

## 1.9.4

### Fixed after first release

- Licence key paste in the License menu and `agentctl license
  activate`. Windows `getpass` reads Ctrl+V as one control
  character in the legacy console, so a pasted key arrived
  near-empty and the server refused it with `bad_request`.
  The key prompt now pastes from the clipboard on Ctrl+V,
  shows one star per character, strips pasted whitespace and
  quotes, and refuses an empty or too-short key locally
  without sending anything to the server.
- Licence key entry formats itself. Paste or type with or
  without strips, with spaces, in lower or upper case: the
  prompt shows grouped stars `*****-****-****-****` with a
  count like `(17/17)`, strips appear automatically between
  groups and are never typed by hand, Backspace crosses groups
  without leaving a stray strip, and a wrong length is refused
  locally in English and Indonesia with the count entered and
  the `AVELO-XXXX-XXXX-XXXX` example. Nothing is sent.

License client for the freemium tiers. Free works without a key.
Pro and Team activate through the license server, bound to one
laptop, with a signed token verified locally, offline grace,
periodic online validation, and a License menu in Easy and
Advanced Mode in English and Indonesia.

### New

- `license_client.py`: activate, validate, deactivate, health,
  and public key against `https://licenseavelo.tamadev.biz.id`.
  JWT EdDSA verified with a bundled public key and a pure Python
  Ed25519 verifier. Bad signature, expired token, unknown tier,
  and another laptop token are refused.
- Tiers with exact server feature names: Free, Pro, Team.
  OCR, layered detection, custom playbook import, and the owner
  dashboard need Pro. Refusals return 402 `license_required`.
- Device hash from MachineGuid and board identity, salted per
  install. Raw machine data is never sent.
- Key and token stored in the user config folder outside the
  install folder, so zip updates do not overwrite them. Revoked
  or expired keys return to Free with a short reason. Data and
  pairing stay.
- Validation online at start in the background and periodically.
  Offline Pro works until `offline_until`, then returns to Free.
- Menu clean and clear: names only, every item explained with a short
  explanation in a new Help menu, English and Indonesia. Help is
  grouped (Basics, Permissions and Playbooks, Account and More,
  Notes) in two aligned columns with space between groups, and its
  prompt matches the only choice, Back. The License prompt now
  matches its real choices too.
  Account Free, Pro bright purple, Team bright orange in the
  header, owner name greeting by time of day when the server
  sends a name, and connection, Permission Type, and pending
  requests in one line. Label is ★ PRO without an asterisk
  and disappears once active. Loading bar for license and
  update work. Pairing waiting yellow, success bright green,
  key press asks replace or cancel [y/N]. Errors show the next
  step. Start.bat opens the menu by itself after a 2.5 second
  splash, no manual Enter.
- `agentctl license` status, activate, validate, deactivate.
  `GET /license` and license summary in status, without key or
  token. Docs in `docs/LICENSE.md` and `docs/LICENSE.id.md`.

### Fixed

- `GET /update-check`, `POST /update-check/skip`, and
  `agentctl update` now need Pro `priority_update`, the same as
  the menu. The menu only checks for updates on open for Pro.
- `GET /playbooks/custom` and `agentctl playbooks --custom`,
  `--validate`, and `--import` now need Pro `custom_playbook`.
  Playbook lists, select, and ensure hide custom playbooks on
  Free instead of showing them.
- Keyboard text presses Shift, Ctrl, and Alt from the keyboard
  layout, so a colon no longer becomes a semicolon and capital
  letters stay capital. Characters missing from the layout are
  refused before typing starts.
- The main menu repeats the last result above the next prompt,
  so a short message is not buried by the long menu redraw.
- The owner dashboard reuses its open tab through local CDP
  when available instead of opening another tab.


## 1.9.3

Update notification, on demand playbooks, navigation map, visual
verification, short word OCR fixes, and an owner dashboard.
The core package stays light. Playbooks live in the repo and are
downloaded only when a task needs them.

### New

- Update checker `update_checker.py`. The menu checks GitHub
  Releases when it opens, at most once a day with a local cache.
  Notification shows the current version, latest version, how
  far behind the current version is in days, months, or years,
  and a short what's new summary from the release notes. It
  offers Download, Later, and Skip this version in English and
  Indonesia. Download verifies SHA256 from the
  release digest, a release without a digest is refused, install
  needs explicit owner approval, and the new version stages
  in place in the same folder. Local pairing and settings
  files are kept, never taken from the zip.
  While the repo is private, the check needs a read only token from
  `AVELO_GITHUB_TOKEN` or the local update config outside the
  package. Without a token the check fails honestly with a simple
  message. The token is never in the package, cache, or log.
- Version switcher in the update menu. Older and newer releases
  are listed from GitHub with installed and latest marks, a
  clear downgrade warning, y/N confirmation before download and
  before install, SHA256 verification, and in-place install
  in the same folder with one backup zip for rollback.
- Hierarchical menu sessions. Playbooks, updates, permission
  settings and requests, Guide, language, and Easy or Advanced
  Mode run on a navigation stack with breadcrumb and session
  separator. Back returns one level to the parent menu with its
  context intact. Shown information is never overwritten and
  there is no sudden jump to the main menu.
- Custom playbooks in declarative JSON or YAML, IaC style:
  `apiVersion: avelo.dev/v1`, `kind: Playbook`, `metadata`, and
  `spec` with steps, detection order, and tuning. Schema in
  `Playbook/playbook.schema.json`, examples in
  `custom-playbooks/example-notepad.yaml` and
  `Playbook/examples/`. Local user folder `custom-playbooks/`
  or `AVELO_CUSTOM_PLAYBOOKS`, validated import with
  `agentctl playbooks --validate`, `--import`, and `--custom`,
  menu and owner API included. A valid custom playbook wins
  over a core playbook with the same id, secret fields are
  refused, and custom playbooks survive updates. Full docs in
  `docs/CUSTOM-PLAYBOOKS.md`, Indonesian summary in
  `docs/CUSTOM-PLAYBOOKS.id.md`.
- GitHub Actions workflow `.github/workflows/release.yml`: a `v*`
  tag runs tests, checks the playbook catalog, builds the bundled
  runtime, builds the zip with `scripts/build_release.py`, writes
  the SHA256 file, and publishes the release.
- Playbooks on demand. Repo folder `Playbook/` holds one folder
  per application: `01-VMware`, `02-Windows-Settings`,
  `03-File-Explorer`, `04-Control-Panel`, `05-Chrome`,
  `06-Firefox`, `07-Edge`, `08-Installer`, each with
  `playbook.json`, its own version, steps, elements, detection
  path, workflows, success evidence, and a `README.md`.
  `Playbook/catalog.json` carries name, version, SHA256, size,
  application, and task keywords. The package carries only the
  catalog snapshot. Avelo selects the playbook a task needs,
  downloads only that one from the repo or a mirror, verifies
  hash and size, and caches it in `playbooks-cache/`. Offline
  with no cache fails honestly. API: `GET /playbooks`,
  `GET /playbooks/select`, `POST /playbooks/ensure`,
  `GET /playbooks/{id}`. CLI: `agentctl playbooks`,
  `agentctl playbooks vmware`, `agentctl playbooks --task ...`.
- Automatic learning stays separate. A verified success with
  evidence becomes a candidate in `playbook-candidates.json`.
  The owner approves or rejects it in the Playbooks menu or the
  owner only API before it becomes a permanent local playbook.
- Navigation map `navigation.py`. Successful menu paths are
  recorded per application in `navigation-map.json`, the fastest
  successful path is reused first, failures drop a path in rank,
  and the fallback when an element changes is OCR text search.
  API: `GET /navigation/plan`, `POST /navigation/record`.
- Visual verification `verify.py` and `POST /verify/visual`.
  Before and after screenshot hash, OCR target text, at most
  2 retries, honest failure with evidence.
- Owner dashboard and team status page at `/dashboard`, served
  by the agent on loopback only. Status, version, session,
  connected team, active tasks, and permission requests.
  Approve or deny needs the owner token in the form, plus PIN
  when set. Never exposed to the public internet. The agent now
  also listens on `127.0.0.1` next to the Tailscale bind so
  owner local pages and endpoints work on the same laptop.
- Advanced Mode menu adds Check for Updates, Playbooks, and
  Owner Dashboard. Easy Mode is unchanged. English and Indonesia
  strings cover the new menu, update prompt, playbooks, and
  dashboard. Capitalization stays tidy, no em dash in menu or docs.

### Fixed

- Short word OCR. Yes and No dialogs: small dialog upscale 4x,
  center dialog search for very short words, and a low score
  fallback for common OCR letter confusions such as Ycs for Yes.
  Exact words always win first.
- View read as a phrase. A dropdown arrow read as the letter v,
  View v, is button decoration, not a phrase word. A standalone
  View wins over View v, View v alone is clickable, and View
  inside a real phrase such as View details is still refused
  without `occurrence`.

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

## v1.9.5 revision

- Token/context optimization with compact and delta responses.
- Free Plan, Pro Plan, Team Plan labels with bold colours.
- Pairing One Session or Permanent until revoked.
- One licence date format, tidy zip layout, dark customizable
  dashboard table, audit export MD/CSV/PDF with logo.
- RAM measurement, animated agent tracker popup with off switch,
  agent name/provider/status view.
- Update check every 5 minutes, first seven hash characters
  compared against GitHub Releases.
- Terms menu, local profiles, platform plan, clock rollback
  protection, integrity manifest, rotating avelo.log.
- Visual fixes from the Windows test: dashboard Plan colour
  per tier (Free red, Pro purple, Team orange), no empty RAM
  pill, honest laptop/agent count, provider/model/task merged
  from the live session; Doctor RAM measured on Windows and
  allowlist counts effective folders; Profile prompt covers
  Back and shows friendly access names; pairing session type
  can be cancelled and shows in the pairing box; Connected
  Agents shows model, task, access, and session with Back;
  warnings wrap to terminal width; Terms is one numbered
  paragraph per point.

- Development patch menu, development only: with
  `"dev_mode": true` in `app/config.json` or `AVELO_DEV_MODE=1`
  the menu shows Download Development Patch. Newest GitHub
  prerelease, tag, size, and SHA256 shown, owner confirms
  before download and install, SHA256 verified, staged in
  place in the same folder keeping config, license, pairing,
  and owner data. No forced restart. Without dev_mode there
  is no menu
  item. First build with the menu installs manually once.
- Config fix: BOM config files from PowerShell parse again,
  unknown owner keys survive rewrites, and an unreadable
  config is never overwritten with defaults. `cdp_opt_in` and
  `dev_mode` are in the default and example config.
