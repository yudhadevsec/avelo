# Avelo v1.9.5

Team and Pro features, plus release workflow fixes.
Check for Updates from v1.9.4 offers this version.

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

- Team one key per member, client ready: when the license
  server sends team name, member name, seat, and seats used
  and total, the License menu and `agentctl license status`
  show them in English and Indonesia. Nothing is shown when
  the server sends no team fields. The key stays bound to
  this laptop only.
- Shared team playbooks: a `team-playbooks/` folder, or
  `AVELO_TEAM_PLAYBOOKS` pointed at a synced or shared
  folder. Share a validated custom playbook from the
  Playbooks menu, `agentctl playbooks --share ID`, or
  `POST /playbooks/team/share`. List with
  `agentctl playbooks --team` or `GET /playbooks/team`.
  Team playbooks join list, select, and ensure for Team
  accounts, after custom playbooks and before the core
  catalog. Free and Pro do not see them. The label is
  ★ TEAM in bright orange and disappears once active.
- Multi laptop dashboard summary: the owner dashboard lists
  this laptop with version and Account tier, plus connected
  clients, with a short connected count. English and
  Indonesia, loopback only as before.
- Audit report: Advanced Mode menu, `agentctl audit-report`,
  and `GET /audit/report` summarize audit actions, results,
  and agents as Markdown. Command details are not copied in
  full and secret values never enter the report. Pro
  `full_access_audit` feature, ★ PRO label disappears once
  active.
- License menu headings are split: Pro features and Team
  features have separate headings, so an active Pro account
  no longer sees Team Playbooks under a Pro heading.
- Licence key entry keeps grouped star masking
  `*****-****-****-**** (17/17)` with automatic strips.
- Release workflow keeps LF line endings before checkout, so
  the playbook catalog hash check passes on Windows runners.
  The catalog script also normalizes CRLF before hashing.
- Update installs preserve `team-playbooks/` next to
  `custom-playbooks/`, pairing, and settings. The old folder
  stays for rollback.
- Full Access runs without approval in every Permission
  Type. Choosing it at pairing shows a risk warning in
  English and Indonesia and asks [y/N]. Help and License
  show the same warning.
- Always allow carries a risk warning in Permission
  Requests, the dashboard, Help, and License: it skips
  approval for that kind of action next time, and the
  permanent choice survives restarts.
- Token and context optimization: compact responses, delta
  only on repeat calls, token budget per profile, and
  `POST /context/compact` plus MCP `avelo_compact`.
- Account shows Free Plan, Pro Plan, or Team Plan. Free Plan
  is bright red, Pro Plan purple, Team Plan orange, all bold.
  Permission Type colours: Strict green, Balanced yellow,
  Free red.
- Pairing asks One Session or Permanent. One Session tokens
  end when the session is released or after 12 hours.
  Permanent tokens last until revoked.
- Licence dates use one format everywhere:
  `13 Jan 2027, 09:43 WIB`.
- The zip is tidy: Start.bat, README, and LICENSE at the
  root, then app/, docs/, assets/, and runtime/. No tests,
  benchmarks, or internal notes inside.
- Dashboard is a dark customizable table like a profile
  manager: columns and theme come from the local profile.
  Connected agents show name, provider, status, and task.
- Audit report exports to Markdown, CSV, and PDF with the
  Avelo logo: `agentctl audit-report --format pdf`.
- Agent RAM is measured in Doctor and the dashboard. The
  tracker popup is a small animated status window that can
  be turned off in the profile.
- Update check runs every 5 minutes against GitHub
  Releases, the source of truth. Same version with a
  different first seven hash characters is offered as an
  update.
- Terms of Service menu, local profiles that survive
  updates, platform plan for Linux, macOS, Android, and
  optional iOS in docs/PLATFORMS.md.
- Security: licence tier comes from signed server claims,
  clock rollback drops to Free until online validation,
  trials are server decided per device and email hash,
  `app/integrity.json` detects local core changes, and
  `avelo.log` is one redacted line per event with rotation.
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
