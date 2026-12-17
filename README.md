[English](README.md) | [Bahasa Indonesia](README.id.md)

![Avelo](assets/avelo-banner.png)

# Avelo

Secure, flexible, lightweight autonomous remote agent.

Avelo lets an approved agent control a Windows laptop over Tailscale:
screenshot, mouse, keyboard, shell, files, and a task queue in one agent.
No installer. No separate GUI. Python is bundled in the release package.

Version 1.9.7. Previously named Agent Remote Controller.

## Works with your agent

![Muse](https://img.shields.io/badge/Claude-API%20%2F%20MCP-444444?style=flat-square)
![ChatGPT](https://img.shields.io/badge/ChatGPT-API%20%2F%20MCP-444444?style=flat-square)
![Gemini](https://img.shields.io/badge/Gemini-API%20%2F%20MCP-444444?style=flat-square)
![Hermes](https://img.shields.io/badge/Hermes-API%20%2F%20MCP-444444?style=flat-square)
![OpenClaw](https://img.shields.io/badge/OpenClaw-API%20%2F%20MCP-444444?style=flat-square)
![Muse AI](https://img.shields.io/badge/Muse%20AI-API%20%2F%20MCP-444444?style=flat-square)
![Dots GPT](https://img.shields.io/badge/Dots%20GPT-API%20%2F%20MCP-444444?style=flat-square)
![Grok](https://img.shields.io/badge/Grok-API%20%2F%20MCP-444444?style=flat-square)
![Claude Duet](https://img.shields.io/badge/Claude%20Duet-API%20%2F%20MCP-444444?style=flat-square)
![MCP clients](https://img.shields.io/badge/MCP%20clients-supported-444444?style=flat-square)

Avelo works with many AI agents, not just one. Muse, ChatGPT,
Gemini, Hermes, OpenClaw, Muse AI, Dots GPT, Grok, Claude Duet,
and other MCP or API agents can use Avelo through its HTTP API
or the MCP adapter in `avelo_mcp.py`. The agent only needs to
call tools or make HTTP requests.

Access stays with the laptop owner. The owner starts Avelo,
chooses an Access Level at pairing, and gives the connecting
agent a one time pairing code. The agent exchanges that code
for its own client token. Access Level, scope, Permission Type,
approval, audit, and the verifier apply the same way to every
agent. The owner can stop Avelo or rotate the token at any time.

## Features

- Status, inventory, processes, services, and network checks
- Full screen and region screenshots
- Mouse, keyboard, scroll, and stepped drag with `drag_path`
- Batch actions in one request, with per action metrics
- Live view over WebSocket and the Windows UI Automation tree
- PowerShell as administrator, without repeated console windows
- Files in allowed folders: list, download, and upload
- Task queue with green, yellow, and red policy, approval,
  verifier, and Markdown reports
- Task items that can resume after a session ends
- Layered detection: browser CDP, UI tree, OCR text, then
  region screenshot. Every result reports the path used
- OCR text click with built in Windows.Media.Ocr.
  Offline, with no separate installer and no model download
- Browser CDP on localhost for Chrome and Edge
- Region hash and wait for screen change
- MCP adapter `avelo_mcp.py` for MCP clients
- Access Level at pairing: who may do what
- Permission Type: when Avelo asks first
- Easy Mode for a simple menu, Advanced Mode for all options
- Guide with automatic readiness checks and a Ready to set result
- Interface language choice: English or Indonesia
- Bright green RUNNING and bright red STOPPED status in the menu.
  `NO_COLOR` is respected
- Pairing code in a clear table. Waiting is yellow with a bar,
  success is bright green. A key press asks replace or cancel
- A short planet logo splash in the center of the terminal, then a
  small logo stays in the menu. The background follows the terminal
- Update notification from GitHub Releases, checked at most once a
  day, showing the current version, latest version, how far
  behind the current version is, and a short what's new summary
  from the release notes, with Download, Later, and Skip this
  version. The SHA256
  digest is verified before install, install needs owner approval,
  and updates apply in place in the same folder after Stop and
  reopening the menu, with one backup zip for rollback
- Application playbooks in the repo `Playbook/` folders, downloaded
  on demand per task and cached locally after SHA256 verification.
  The core package stays light and carries only the catalog
- Navigation map per application: fastest successful path first,
  OCR fallback when an element changes
- Visual verification: before and after screenshot hash, OCR target
  text, at most 2 retries, honest failure with evidence
- Owner dashboard on this laptop only, with status, version,
  session, connected team, and permission decisions by owner token
- License menu in Easy and Advanced Mode. Free works without a
  key. A licence key unlocks Pro or Team through the license
  server, bound to one laptop, with offline grace and a signed
  token verified locally. See [docs/LICENSE.md](docs/LICENSE.md)

## Requirements

- Windows 10 or Windows 11
- Tailscale, on the same tailnet as the connecting agent
- Administrator approval through UAC at start
- A Windows OCR language pack for OCR text click, if not already installed

Python does not need to be installed. The release package includes it.

## Installation

1. Make sure Tailscale is active on the same tailnet.
2. Unzip the release package to any folder.
3. Double click `Start.bat`, then click Yes on the UAC prompt.
4. Choose `1. Start`. Check that the status is `RUNNING`
   and `Admin: Yes`.
5. Choose `5. Guide`. When every check passes, it shows Ready to set.
6. Choose `4. Pairing`, then choose the Access Level.
   Give the pairing code to the agent that will connect.

Keep the menu open. Exit stops Avelo.

## Pairing

The laptop owner chooses `4. Pairing` in the menu and picks an
Access Level. The code is valid for 5 minutes and can be used once.
The connecting agent exchanges the code for its own client token.
See [API.md](API.md) for the redeem request.

The master token is never shown in the menu and is never printed
to a log. Client tokens are stored on the laptop only as hashes.
Share the pairing code and the owner name only. Never share a token.

## Menu

Double click `Start.bat` and click Yes on the UAC prompt. A short
planet splash shows for about 2.5 seconds, then the menu appears
by itself. No Enter needed.

Easy Mode is the default. The menu stays short, names only.
Explanations live in **Help**, before Exit:

 1. Start
 2. Status
 3. Stop
 4. Pairing
 5. Guide
 6. Owner Dashboard \u2605 PRO
 7. License
 8. Security
 9. Bahasa / Language
10. Advanced Mode
11. Profile
12. Connected Agents
13. Terms of Service
14. Help
15. Exit

If a permission request is waiting, Permission Requests appears
in Easy Mode after Guide, before Owner Dashboard.

Advanced Mode keeps items 1 to 5 the same, then Permission
Requests, Permission Settings, Security, Playbooks, Owner
Dashboard, Check for Updates, Audit Report, License, Doctor,
Emergency Stop, Logs, Rotate Token, Bahasa / Language,
Easy Mode, Profile, Connected Agents, Terms of Service,
Help, and Exit last.

The header shows `Account: Free`, `Account: Pro` in bright
purple, or `Account: Team` in bright orange. After activation,
if the license server sends an owner name, Avelo greets that
name by time of day, for example "Good morning, Yudha Pratama,
ready to automate?" One line under the header shows connection,
Permission Type, Security Mode, and pending requests.

Pro items carry a bright purple \u2605 PRO label. The label
disappears once the feature is active. Choosing one as Free
shows a Pro only message with the next step. License and update
work shows a clean loading bar while it waits. Pairing waiting
is yellow with a progress bar, success is bright green and bold.
Pressing a key while pairing waits asks whether to replace the
code or cancel pairing, [y/N]. Errors end with a Next step line.
Submenus show a breadcrumb, and Back returns one level with
context intact.

## Language

Choose Language / Bahasa in the menu, then English or Indonesia.
The choice is saved locally in `language.txt` and applies to the menu,
pairing, permission requests, and status labels.
`AVELO_LANGUAGE=en` or `AVELO_LANGUAGE=id` overrides the saved choice.
Without a saved choice, Avelo follows the system language,
then defaults to Indonesia.

## Access Level

Access Level is chosen at pairing. It decides who may do what.

| Access Level | May do | Internal role |
|---|---|---|
| Full Access | Everything, including permission settings and tokens | `owner` |
| Control | Control the screen and run commands, within scope | `operator` |
| View Only | View status and screenshot only | `viewer` |
| Log Only | View status, audit log, and task reports only | `auditor` |

Older pairings without a role keep Control with full scope,
so existing connections do not break.

Warning: Full Access runs without approval, including risky
actions and permission settings. Give it only to an agent you
fully trust. Revoke it with Rotate Token or Stop. Choosing
Full Access at pairing shows this warning and asks [y/N].

## Permission Type

Permission Type decides when Avelo asks first.
It is separate from Access Level.
Change it in Advanced Mode under Permission Settings.
Balanced is the default.

| Permission Type | Normal actions | Risky actions | Dangerous actions |
|---|---|---|---|
| Strict | Run | Ask first | Ask first |
| Balanced | Run | Ask first | Blocked |
| Free | Run | Run, within scope | Blocked |

Permission requests are decided by the laptop owner in the
Permission Requests menu:

- Allow this once
- Always allow while Avelo runs
- Always allow, also after Avelo restarts
- Deny

In Strict, the two Always allow choices are unavailable.
Warning: Always allow skips approval for this kind of action
next time. The permanent choice also survives restarts.
Revoke it in Permission Settings.
Temporary permission lasts only while Avelo runs.

## Security Mode

Security Mode sets the screen content filter. It is separate
from Access Level and Permission Type. Change it in the
Security menu in Easy Mode or Advanced Mode. Balanced is
the default.

| Security Mode | Content filter | Plan |
|---|---|---|
| Strict | Full prompt injection filter | Every Plan |
| Balanced | Basic filter with a warning | Every Plan |
| Free | No Avelo content filter | Pro Plan and Team Plan |

Free mode needs a risk warning screen and explicit
confirmation. Full Access plus Free gets the strongest
warning. The mode is stored in the local profile and
survives updates. Dropping to Free Plan while in Free mode
returns to Balanced automatically.

Secret redaction, audit log, emergency stop, Access Level,
and Permission Type stay on in every mode. Free mode does
not raise permissions by itself. The connected agent policy
still applies and cannot be turned off from this menu.
Permanent permission is stored locally until revoked in
Permission Settings. No one can approve their own request.

## Guide: Ready to Set

Choose `5. Guide`, or run `agentctl guide`.
Guide checks administrator rights, Tailscale, address and port,
the running agent, firewall, pairing, Access Level, Permission Type,
OCR readiness, and UI tree readiness.
Each check shows pass or not yet, with the fix when it does not pass.
When every check passes, Guide shows Ready to set.

In the menu, `[OK]` and Ready to set are bright green and bold,
warnings are yellow and bold, and failed checks are bright red and bold.

## Live State

Live state reads screen structure first. Screenshot is the
last path. A snapshot lists the active window and elements
with a ref, role, name, bounds, and action patterns. A delta
since the last snapshot sends only what changed. Actions use
`snapshot_id` and `ref` and are revalidated before they run,
so a changed element stops as `stale_ref` instead of a blind
click. Password field values are never read.

Recognition order: direct path, UI Automation, CDP
Accessibility for an opt-in browser, OCR on changed regions,
Set-of-Mark, then region and full screenshot. Live state is
Pro Plan and Team Plan. Agent state is one language for the
popup, dashboard, API, and MCP: connecting, idle, working,
waiting_approval, done, failed.

## Detection and OCR

Detection runs in layers, in this order:

1. Browser CDP, for Chrome and Edge with remote debugging on localhost
2. UI tree, through Windows UI Automation, with a Win32 fallback
3. OCR text, through built in Windows.Media.Ocr
4. Region screenshot, then a coordinate click as the last path

Every result reports the path used and the attempts per layer.
Duplicate candidates are refused. A word that only appears inside a
longer phrase, for example Video inside Video singkat, is not clicked.
The agent does not guess a click. Choose an occurrence or narrow
the region instead.

OCR runs locally on the laptop. Region images are not sent out.
Windows OCR gives no confidence score, so the `confidence` field
is always `null`. If OCR is unavailable, the endpoint answers `501`
with a clear reason.

CDP is read from localhost only. Never expose the CDP port.
Avelo does not enable CDP and does not change how the browser is opened.

## Updates

When the menu opens, Avelo checks GitHub Releases at most once a
day. A newer version shows the current version, the latest
version, how far behind the current version is in days, months,
or years, and a short what's new summary from the release notes.
It then offers Download, Later, Skip this version, and Choose
another version. The version switcher lists older and newer
releases from GitHub, marks the installed and latest versions,
warns clearly before a downgrade, and asks y/N before download
and again before install. An empty answer means No.
Download verifies the SHA256 digest from the release before
anything is installed. Install happens only after the owner says
yes, staged in a hidden `.avelo-update` folder inside the same
install folder. Stop Avelo, close the menu, and open `Start.bat`
again in the same folder: the update applies in place before the
agent starts. No new version folder. Config, license, pairing,
and owner data are never overwritten. The previous version is
kept as one backup zip at `.avelo-update/backup.zip` for
rollback. If the agent is still running, applying is deferred
with a clear message.

While the repo is private, the check needs a read only
GitHub token from `AVELO_GITHUB_TOKEN` or the local update config
outside the package, at `%LOCALAPPDATA%\Avelo\update.json` on
Windows with a `github_token` field. Without a token the check
fails honestly with a simple message. The token is never inside
the package, the cache, or a log. `AVELO_NO_UPDATE_CHECK=1`
turns the menu check off. Advanced Mode also has Check for
Updates for a forced check, and `agentctl update --force` does
the same from the CLI.

Releases are built by GitHub Actions on a `v*` tag: tests run,
the bundled runtime is built, the zip and its SHA256 file are
published to the release.

Menu sessions are hierarchical. Playbooks, updates, permission
settings and requests, Guide, language, and Easy or Advanced
Mode are submenus on a navigation stack with a breadcrumb and a
session separator. Back returns one level to the parent menu
with its context intact, never straight to the main menu, and
information already shown is never overwritten.

## Playbooks On Demand

Playbooks live in the GitHub repo under `Playbook/`, one folder
per application: `01-VMware`, `02-Windows-Settings`,
`03-File-Explorer`, `04-Control-Panel`, `05-Chrome`, `06-Firefox`,
`07-Edge`, `08-Installer`, and the Pro kits `09-Cybersecurity`,
`10-DevOps`, and `11-Office`. Each folder has `playbook.json`
with its own version, steps, elements to find, main detection
path, workflows, and success evidence, plus a `README.md`.

Installing Avelo does not download every playbook. The core
package carries only `Playbook/catalog.json`, a small snapshot
with each playbook name, version, SHA256 hash, size, application,
and task keywords. When a task arrives, Avelo picks the playbook
it needs from the catalog, downloads only that one from the repo
or a mirror, verifies the SHA256 hash and size, and caches it in
`playbooks-cache/`. The next task reuses the cache. The catalog
refreshes at most once a day, with the cached or bundled snapshot
as offline fallback. If the laptop is offline and the playbook is
not cached yet, Avelo fails honestly. It does not guess steps.

A mirror can be set with `AVELO_PLAYBOOK_BASE_URL`, pointing at a
folder that holds `catalog.json` and the playbook folders. Repo
access uses the same read only token as update checks.

Existing 1.9.6 installs receive new kits through the daily
catalog refresh, no new zip needed. Delete
`playbooks-cache/catalog.json` to force a refresh now. Kits
carry `tier: pro` metadata; the 1.9.6 client does not enforce
it yet, server-side gating comes with the licence server.

Playbooks can grow any time without a new Avelo release. Edit the
folder, bump its version, run
`python scripts/build_playbook_catalog.py`, and commit. Automatic
learning stays separate: a verified success becomes a candidate,
and the owner approves it in the Playbooks menu before it becomes
a permanent local playbook.

Custom playbooks are your own declarative JSON or YAML files,
like infrastructure as code, in `custom-playbooks/` next to
Avelo. Copy `custom-playbooks/example-notepad.yaml`, tune the
elements, detection order, retry, and timeout for your
application, then validate and import:

```text
agentctl playbooks --validate my-playbook.yaml
agentctl playbooks --import my-playbook.yaml
agentctl playbooks --custom
```

A valid custom playbook wins over a core playbook with the same
id. Validation refuses secret fields, and a playbook can never
raise permissions or approve its own risky actions. Full
format, tuning, evidence, and troubleshooting:
[docs/CUSTOM-PLAYBOOKS.md](docs/CUSTOM-PLAYBOOKS.md).
Indonesian summary:
[docs/CUSTOM-PLAYBOOKS.id.md](docs/CUSTOM-PLAYBOOKS.id.md).

CLI: `agentctl playbooks` lists the catalog and cache state,
`agentctl playbooks vmware` downloads or reuses one playbook, and
`agentctl playbooks --task "start the DC virtual machine"` picks
by task.

## Navigation Map and Visual Verification

Successful menu paths are recorded per application in
`navigation-map.json`. The next task reuses the fastest successful
path first. When an element changes and the old path fails, the
failure is recorded and the fallback is OCR text search, then
visual verification.

Visual verification compares before and after screenshots by
hash, proves target text with OCR, retries at most 2 times, and
reports honest failure with evidence when the screen did not
change or the text is not there.

Short OCR words got specific fixes. A small Yes or No dialog is
upscaled 4x and the center dialog area is searched. An exact
standalone word wins over a phrase, and a dropdown arrow read as
the letter v, for example View v, no longer beats a standalone
View and can be clicked when it is the only candidate.

## Owner Dashboard

Advanced Mode, Owner Dashboard, opens a local page from the agent
at `http://127.0.0.1:8765/dashboard`. It shows status, version,
a multi laptop summary with this laptop and connected clients,
the active session, the connected team, active tasks, and
permission requests. Approve or deny needs the owner token typed
into the form, plus the PIN when one is set. The page only works
from this laptop through loopback. It is never exposed to the
public internet, and the token never goes in the URL or a cookie.

## MCP

`avelo_mcp.py` is an MCP stdio server that wraps the HTTP API.
Tools: `avelo_status`, `avelo_claim`, `avelo_release`,
`avelo_screenshot`, `avelo_batch`, `avelo_find_smart`,
`avelo_click_smart`, and `avelo_shell`.

```bash
AVELO_URL=http://100.x.x.x:8765 AVELO_TOKEN=<token> python avelo_mcp.py
```

The token is still required. Session, Access Level, scope, and
Permission Type still apply in the agent. The adapter never prints the token.

## Performance

![Avelo v1.9.7 performance chart](assets/avelo-performance-v197.png)

Measured on a real Windows laptop, Windows laptop.
v1.9.7 was measured on 17 December 2026, v1.9.6 on
15 December 2026. Honest numbers, including failures.
Every version gets this chart, regenerated by
`scripts/benchmark_chart.py` from measured data only.
The v1.9.6 chart is kept at `assets/avelo-performance.png`.

v1.9.7 targeted revalidation, final Windows session:

| Check | Result | Time |
|---|---|---|
| Click Calculator Seven by ref | 10/10 passed | median act 1,820 ms server |
| Act time, server total | range 1,468 to 2,219 ms | p95 2,125 ms |
| Targeted revalidation counter | success 11, failed 0, full_detect 0 | 10 clicks + 1 set_text |
| set_text Notepad | passed, readback matched | included in counter above |
| Delta read | 711 to 752 B across 1.9.7 sessions | v1.9.6: 722 B, no size claim |
| Doctor | 15/15, up from 14 checks in v1.9.6 | proven earlier the same day |

That median is not 150 ms. At 1,820 ms median and
2,125 ms p95, server act time is well above a 150 ms
target. The total includes fresh UI Automation
revalidation and synchronous settle checks before the
click. It is not a blind cached click, and it is not
instant.

The early v1.9.7 Windows builds failed this path.
Targeted revalidation never succeeded: the success
counter stayed at 0. Clicks first failed 10 of 10 with
409 stale_ref and zero clicks, then, after a fallback
fix, passed 10 of 10 through full-snapshot fallback
instead, with median client act time 3,884 ms
including proxy overhead. The cause was the targeted
query searching a window-title tree that fell back to
Win32 and could not see XAML elements. The fix runs
targeted revalidation on the same foreground UI
Automation tree as the snapshot, with strict identity
matching. Only then did the counter reach success 11
with failed 0 and full_detect 0. The 3,884 ms client
number and the 1,820 ms server number were measured
differently, so they are not a pure speedup ratio.

Doctor 15/15, stale_ref with zero clicks, and a clean
audit were proven earlier on 17 December on the build
before the targeted fix. They were not repeated in the
final targeted session.

v1.9.6 live state retest:

| Check | Result | Time |
|---|---|---|
| Doctor | 10/10 | 2.19 s |
| Snapshot Explorer | 98 UIA elements, settled, 19,343 B | 2.70 s |
| Snapshot Settings | 91 elements, settled, 17,158 B | 2.81 s |
| Snapshot Notepad | 39 elements, settled, 8,151 B | 2.47 s |
| Delta read | 722 B | 2.35 s |
| Wait settle | attempts 2 | 0.39 s |
| OCR, no changed region | 0 elements, note given | 1.34 s |
| Click ref | passed | 2.79 s |
| Old snapshot | 409 stale_ref, zero clicks | 0.92 s |

Before the payload fixes, the Explorer snapshot was
34,386 B and the delta 1,452 B. OCR region first took
12.69 s reading 128 elements across the window. The retest
had no changed region and read 0 elements. Different
conditions, not a pure speed claim.

First v1.9.6 benchmark: 15 of 16 passed. The failure was
an old snapshot clicking another element, since fixed and
proven stale_ref with zero clicks in the retest. set_text
content matched exactly on Windows, but the API gave a
false verify_failed, twice. Readback now finds the element
by runtime id first, then fingerprint, and tolerates editor
trailing newlines. Fixed in tests, and set_text readback
passed on Windows in the v1.9.7 session above.

Earlier versions:

- OCR text click v1.9.2 rose from 5/10 to 8/10 to 9/10 to
  10/10 first attempt. Brutal benchmark: 13/15.
- Region screenshot v1.9.1: 44% faster and 88% smaller
  than a full screenshot. General GUI v1.9.1: 77 actions
  in 89.2 s. Drag 1.4 to 1.6 s.
- 10-step benchmark v1.9.5: 10/10 on real Windows.
- Test suite: v1.9.5 264 passed, v1.9.6 358 passed,
  v1.9.7 374 passed.

## Security

- Bind only to Tailscale or localhost. Never expose Avelo to the internet.
- Every endpoint needs a token. Control actions need a session claim.
- Tailnet requests are signed with HMAC-SHA256. The official
  client never sends the token on the wire. Bearer is loopback
  owner CLI only. Signing is not payload encryption, that still
  comes from Tailscale WireGuard.
- On Windows, the licence file, master token, and device salt
  are DPAPI-encrypted for the owner account. Core file changes
  are detected at start and in Doctor, and Pro features and
  Free security mode are held on a modified build.
- No Authenticode signing yet, and the Python source is
  readable. Reverse engineering is still easy. Pro defence
  stays on the licence server.
- One laptop, one active control session.
- Pairing is single use and valid for 5 minutes.
- The owner can stop Avelo at any time from the menu.
- Tokens are never printed and never written to a log.
- Treat a token like an administrator password.
  If a token leaks, use Rotate Token in Advanced Mode,
  then start and pair again.

Detail: [SECURITY.md](SECURITY.md).

## Documents

- [README.id.md](README.id.md): Indonesian version of this file
- [API.md](API.md): endpoints and example requests
- [CHANGELOG.md](CHANGELOG.md): changes per version
- [SECURITY.md](SECURITY.md): token and access rules
- [BUILD-RUNTIME.md](BUILD-RUNTIME.md): release package
- [RELEASE-NOTES-v1.9.7.md](RELEASE-NOTES-v1.9.7.md): this release
- [RELEASE-NOTES-v1.9.6.md](RELEASE-NOTES-v1.9.6.md): previous release
- [Playbook/README.md](Playbook/README.md): on demand playbooks
- [LICENSE](LICENSE): Apache License 2.0

## License

Apache License 2.0. Copyright 2026 Yudha Pratama.
See [LICENSE](LICENSE).

## v1.9.5

Doctor, Emergency Stop with Ctrl+Alt+Shift+E, Set-of-Mark,
wait_text, batch verifier, background jobs, native approval,
allowlist, prompt injection guard, local MCP Doctor and
marks tools, and a server decided Pro Trial client.
Team keeps one key per member, shared team playbooks, and
the multi laptop dashboard. Clean menu, English and
Indonesia, bright purple star PRO and bright orange star
TEAM labels that disappear once active.

## v1.9.5

Free Plan, Pro Plan, Team Plan. Pairing One Session or
Permanent. Compact token-saving responses, dark customizable
dashboard, audit export MD/CSV/PDF, Terms menu, local
profiles, update check every 5 minutes by hash prefix.

## v1.9.6

Security menu: Strict, Balanced, and Free with no content
filter for Pro Plan and Team Plan, with a risk warning and
explicit confirmation. Mode indicator in the menu header,
owner dashboard, and agent status popup.

Download Patch menu for every user: it takes the newest
official patch from the GitHub prerelease channel of
yudhadevsec/avelo between stable releases, shows tag, size,
and SHA256, asks before download and before install, verifies
SHA256, and stages the patch in the same folder keeping
config, license, and pairing. Stop, close the menu, and reopen
`Start.bat` to apply it in place. A patch that is not newer
than the installed one is not offered again. Stable releases
still come through the Update menu.

## v1.9.7

Performance work with the safety checks kept. Cached refs
are revalidated on fresh data before any click, never
clicked blind. Adaptive settle, parallel CDP and UI tree
detection with OCR fallback, UI tree cache, async audit
queue, and `GET /metrics/latency`. Doctor grows from 14
to 15 checks. Test suite: 374 passed. On real Windows,
targeted clicks passed 10/10 with counter success 11,
median server act 1,820 ms and p95 2,125 ms, after early
builds where targeted revalidation never succeeded and
clicks only passed through full-snapshot fallback.
