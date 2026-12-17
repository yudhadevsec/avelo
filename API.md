# Avelo API

Plain HTTP API. Not tied to any specific service.
Other agents, scripts, and applications can use it.
MCP clients can use `avelo_mcp.py`. See the MCP Adapter section.

Requirements:

- On the same tailnet
- A valid pairing token or master token
- Agent name and task sent in the headers

## Address

```text
http://<tailscale-ip>:8765
```

Examples in this document use `100.x.x.x`.
Replace it with the Tailscale address of the target laptop.

## Headers

Requests from the tailnet are signed with HMAC-SHA256.
The token itself is never sent by the official client.

```text
X-Avelo-Key-Id: <first 16 hex of SHA256(token)>
X-Avelo-Timestamp: <unix seconds>
X-Avelo-Nonce: <random hex>
X-Avelo-Signature: <HMAC-SHA256 hex>
X-Agent-Name: AgentName
X-Agent-Task: Task being worked on
```

The signing key is `SHA256(token)`. The signed text is the
method, the path with query, the timestamp, the nonce, and the
SHA256 hex of the body, one per line. The server accepts a
timestamp within 120 seconds and rejects a reused nonce.
A changed body, an old timestamp, or a replay returns `401`.

`Authorization: Bearer <token>` is accepted only from loopback
on the laptop itself, for the owner CLI. Bearer from the tailnet
is refused. Pairing redeem is the one unsigned endpoint, because
the client has no token yet.

Use `connor_client.py` or the MCP adapter. They sign for you.
Never write a token in a repo, a log, or a public chat.

## Pairing

The laptop owner chooses `4. Pairing` in the menu and picks an
Access Level: Full Access, Control, View Only, or Log Only.
The code is valid for 5 minutes and can be used once.

Exchange the code for a client token:

```bash
curl -X POST http://100.x.x.x:8765/pair/redeem \
  -H "Content-Type: application/json" \
  -d '{"code":"ABCD-EFGH","client_name":"AgentName"}'
```

The response contains `token`.
Store that token in a safe place.
A client token cannot create a new pairing code.

## Session

Only one agent can control a laptop at a time.

Claim the session before changing the laptop:

Use the official client, it signs the request:

```python
from connor_client import AgentClient

client = AgentClient("http://100.x.x.x:8765", token="<token>",
                     agent_name="AgentName", task="Check the lab")
client.claim()
```
```

If another agent is using the laptop, the response is `409`.
Wait for the session to finish. Do not force it.

Send a heartbeat for long tasks. Add a short `activity`
note and it shows live in the small status popup at the
top center of the laptop screen:

```json
{"agent":"AgentName","activity":"Opening VMware"}
```

Endpoint: `POST /session/heartbeat`

Release the session when done:

```json
{"agent":"AgentName","reason":"Task done"}
```

Endpoint: `POST /session/release`

The session is released automatically after 10 minutes without activity.

## Read Endpoints

These endpoints need a token, but no session.

| Method | Endpoint | Returns |
|---|---|---|
| GET | `/health` | Version, hostname, admin, uptime |
| GET | `/status` | Agent status, screen, address, session |
| GET | `/inventory` | OS, CPU, RAM, disk, services, VM processes |
| GET | `/processes?limit=100` | Process list |
| GET | `/services?limit=100` | Service list |
| GET | `/screenshot?quality=70` | JPEG screenshot, region supported |
| GET | `/sessions` | Active session and short history |
| GET | `/update-check` | GitHub Releases update check, cached daily, Pro |
| GET | `/files?path=<path>` | Contents of an allowed folder |
| GET | `/files/download?path=<path>` | Download a file |
| POST | `/network/diagnose` | IP, DNS, ping, and TCP check |

Network check example:

```json
{"target":"192.168.80.10","port":53}
```

`target` and `port` may be omitted.
Without a target, the response only contains the laptop network info.

Default file folders: Documents, Downloads, and Desktop.
Paths outside the allowed folders are refused.

## Control Endpoints

These endpoints need a token and an active session.

| Method | Endpoint | Does |
|---|---|---|
| POST | `/mouse` | Move, click, scroll, drag |
| POST | `/keyboard` | Type text or press keys |
| POST | `/shell` | Run PowerShell |
| POST | `/apps/launch` | Open an application |
| POST | `/processes/kill` | Stop a process |
| POST | `/services/control` | Start, stop, restart a service |
| POST | `/files/upload?path=<folder>` | Upload a file, max 50 MB |
| POST | `/agent/stop` | Stop the agent |

### Mouse

Move only:

```json
{"x":960,"y":540}
```

Left click:

```json
{"x":960,"y":540,"click":"left"}
```

`click` values: `left`, `right`, `middle`, or `double`.

Scroll:

```json
{"scroll":-3}
```

Drag from a start point to an end point:

```json
{"x":400,"y":300,"drag_x":800,"drag_y":300}
```

### Keyboard

Type text:

```json
{"text":"File Explorer"}
```

Press a key:

```json
{"keys":["enter"]}
```

Key combination:

```json
{"keys":["ctrl","s"]}
```

Supported special keys:
`enter`, `tab`, `esc`, `escape`, `space`, `backspace`, `delete`,
`up`, `down`, `left`, `right`, `home`, `end`, `pageup`, `pagedown`,
`insert`, `f1` to `f12`, `ctrl`, `alt`, `shift`, and `win`.
A single letter or digit also works, for example `a` or `1`.

### Shell

```json
{"command":"Get-ComputerInfo | Select-Object CsName,OsName","timeout":30}
```

`timeout` is in seconds, from 1 to 300.
Output is limited to 20,000 characters.
Some clearly destructive commands are blocked, but the shell is
still full control. Use it only for tasks the laptop owner approved.

### Applications, Processes, and Services

Open an application:

```json
{"name":"notepad.exe","args":""}
```

Stop a process:

```json
{"pid":1234}
```

Control a service:

```json
{"name":"Spooler","action":"restart"}
```

`action` values: `start`, `stop`, or `restart`.

### File Upload

```bash
Signed like every tailnet request. The signature covers the
multipart body bytes. Use the official client or sign the exact
body you send.
```

The destination folder must be inside an allowed folder.

## Python Example

```python
from connor_client import AgentClient

client = AgentClient("http://100.x.x.x:8765", token="<token>",
                     agent_name="AgentName",
                     task="Check laptop status")
status = client.connect()
print(status["hostname"], status["is_admin"])
```

For control, claim the session first, do the actions, then release.

## v1.7.0

### Live View WebSocket

```text
ws://100.x.x.x:8765/live?fps=8&quality=55&agent=AgentName
```

- `fps`: 1 to 15, default 8
- `quality`: 10 to 95, default 55
- Signed HMAC headers, same as HTTP. Bearer only from loopback
- Live view only runs with a valid token and an active session
  owned by the same agent
- The server sends a JSON `hello`, then pairs of JSON `frame_meta`
  and binary JPEG
- A frame is only sent when the screen hash changes.
  A JSON `heartbeat` is sent every 5 seconds
- The client may send `{"type":"ping"}`, `{"type":"mouse",...}`,
  `{"type":"keyboard",...}`, or the batch below

```json
{"type":"batch","stop_on_error":true,"actions":[
  {"type":"click_element","name_contains":"Apply"},
  {"type":"wait_ui","screen_stable_ms":500,"timeout_ms":5000}
]}
```

### Batch Actions

Endpoint: `POST /actions/batch`. Needs a token and an active session.

```json
{
  "stop_on_error": true,
  "actions": [
    {"type":"click_element","name_contains":"Subnet mask"},
    {"type":"keys","keys":["ctrl","a"]},
    {"type":"text","value":"255.255.255.224"},
    {"type":"click_element","name_contains":"Apply"},
    {"type":"wait_ui","screen_stable_ms":500,"timeout_ms":5000}
  ]
}
```

Action types: `mouse`, `drag_path`, `keyboard`, `text`, `keys`, `wait_ms`,
`wait_ui`, `click_element`, `set_value`, `invoke_element`.
The result contains the status of each action. The audit log only
records the count and type of actions, not the typed text.

### Accessibility Tree

All UI endpoints need a token and an active session.

| Method | Endpoint | Does |
|---|---|---|
| GET | `/ui/tree?max_depth=6&max_elements=500&window_title=` | UI element tree |
| POST | `/ui/find` | Find an element by name, automation_id, role, class, window |
| POST | `/ui/click` | Click a found element. Coordinates are computed in the agent |
| POST | `/ui/set-value` | Set an element value, for example a text field |
| POST | `/ui/invoke` | Invoke a button or element that supports InvokePattern |
| POST | `/ui/wait` | Wait for a window, an element, or a stable screen |

Find and click a button example:

```json
{"name_contains":"Apply","window_title":"Virtual Network Editor"}
```

Set value example:

```json
{"name_contains":"Subnet mask","value":"255.255.255.224"}
```

Wait for UI examples:

```json
{"window_title_contains":"Virtual Network Editor","timeout_ms":10000}
```

```json
{"element_name_contains":"Apply","timeout_ms":10000,"poll_ms":250}
```

```json
{"screen_stable_ms":500,"timeout_ms":10000}
```

An element contains `id`, `name`, `role`, `class_name`, `automation_id`,
`rect`, `center`, `enabled`, `visible`, `value`, `depth`, and
`window_title`. Password values are never returned.

The main path uses built in Windows UI Automation.
If UIA fails or the tree is empty, the agent falls back to Win32
`EnumWindows` and `EnumChildWindows`. The fallback only sees classic
HWND controls. XAML, Electron, and canvas applications may not be
fully visible. For those, screenshot and coordinates remain the last path.

### Python Client Helper

`connor_client.py` provides `connect`, `claim`, `screenshot`,
`live_frames`, `batch`, `ui_tree`, `find`, `click_element`, `set_value`,
`invoke_element`, and `wait_ui`. The token is read from an argument
or the `AVELO_TOKEN` environment variable.
`AGENT_REMOTE_TOKEN` is still accepted.

## New in v1.9.3

### Update Check

```text
GET  /update-check?force=false&lang=en
POST /update-check/skip?version=1.9.4
```

The menu checks GitHub Releases when it opens, at most once a
day, with a local cache in `update-cache.json`. A newer version
shows the current version, latest version, version age, and a
short what's new summary, then offers Download, Later, Skip this
version, and Choose another version in English or Indonesia.
The version switcher lists older and newer GitHub releases with
installed and latest marks, warns before a downgrade, and asks
y/N before download and before install. Menu sessions are
hierarchical: submenus keep their context and Back returns one
level to the parent menu. The response carries
`current_version`, `latest_version`, `update_available`,
`summary`, `summary_lines`, `behind_days`, `age_days`,
`far_behind`, `notification`, `asset` with `name`, `url`,
`size`, and `sha256` from the release digest, plus `from_cache`
and a simple `message`.

While the repo is private, the check needs a read only token from
`AVELO_GITHUB_TOKEN` or the local update config outside the
package. Without a token it fails honestly with a simple
message. The token is never in the response, the cache, or a log.
Download verifies SHA256 against the release digest. A release
without a digest is refused. Install needs explicit owner
approval and goes to a new folder. The old folder stays for
rollback. Skip is owner only from loopback with the master token.

GitHub Actions workflow `.github/workflows/release.yml` runs on
a `v*` tag: tests, playbook catalog check, bundled runtime
build, zip build, SHA256 file, and release publish.

### Playbooks On Demand

Playbooks live in the repo under `Playbook/`, one folder per
application: `01-VMware`, `02-Windows-Settings`,
`03-File-Explorer`, `04-Control-Panel`, `05-Chrome`, `06-Firefox`,
`07-Edge`, `08-Installer`. The core package carries only
`Playbook/catalog.json`. Installing Avelo downloads no playbook.

```text
GET  /playbooks
GET  /playbooks/select?task=start+the+DC+virtual+machine
POST /playbooks/ensure        {"task":"start the DC virtual machine"}
POST /playbooks/ensure        {"playbook_id":"vmware"}
GET  /playbooks/vmware
GET  /playbooks/custom
POST /playbooks/custom/validate  {"filename":"my.yaml","content":"..."}
POST /playbooks/custom/import    {"filename":"my.yaml","content":"...","overwrite":false}
GET  /playbooks/team
POST /playbooks/team/share       {"playbook_id":"my-playbook","overwrite":false}
GET  /playbooks/candidates
POST /playbooks/candidates    {"playbook":{...},"evidence":"...","verified":true}
POST /playbooks/candidates/{id}/approve
POST /playbooks/candidates/{id}/reject
```

`GET /playbooks` returns the catalog only: id, name, version,
app, folder, size, sha256, keywords, and `cached`. It downloads
no playbook content. The catalog refreshes at most once a day,
with cached or bundled snapshot as offline fallback.

Select scores task keywords against the catalog and returns the
best match plus ranked candidates, still without downloading.
Ensure downloads only the needed playbook from the repo or the
`AVELO_PLAYBOOK_BASE_URL` mirror, verifies SHA256 and size
against the catalog before use, and caches it in
`playbooks-cache/`. A hash mismatch is refused and not cached.
Offline with no cache answers `503` with an honest message.
Steps are never guessed. Each playbook has its own version, so
playbooks can be enriched without a new Avelo release. Regenerate
the catalog with `python scripts/build_playbook_catalog.py`.

Custom playbooks are declarative JSON or YAML files, IaC style,
in the local `custom-playbooks/` folder or
`AVELO_CUSTOM_PLAYBOOKS`. A valid custom playbook wins over a
core playbook with the same id. List, validate, and import need
Pro `custom_playbook`. Validate and import are owner
only from loopback. Secret fields are refused and a playbook
cannot raise permissions. Full format, tuning, evidence, and
troubleshooting: `docs/CUSTOM-PLAYBOOKS.md`, Indonesian
summary `docs/CUSTOM-PLAYBOOKS.id.md`. CLI:
`agentctl playbooks --validate FILE`, `--import FILE`, and
`--custom`.

Team playbooks are shared custom playbooks in the local
`team-playbooks/` folder, or `AVELO_TEAM_PLAYBOOKS` pointed at
a synced or shared folder. List and share need Team
`team_playbooks`; share also needs Pro `custom_playbook` and is
owner only from loopback. Team playbooks join select and ensure
after custom playbooks and before the core catalog. Free and
Pro get `402` and never see the team list. CLI:
`agentctl playbooks --team` and `--share ID`.

Automatic learning is separate. A verified success with evidence
becomes a candidate. Only the owner, from loopback with the
master token, approves or rejects it. Approved candidates become
permanent local playbooks in `learned-playbooks.json`.

### Navigation Map

```text
GET  /navigation/plan?app=VMware&goal=Power+On
POST /navigation/record  {"app":"VMware","goal":"Power On",
  "path":[{"action":"click","element":"Power On","detection":"ui_tree"}],
  "duration_ms":1200,"success":true}
```

Successful paths are recorded per application in
`navigation-map.json`. Plan returns the fastest successful path
first, plus an OCR fallback step for when an element changes.
Record with `success:false` marks the old path as failed so it
drops in rank. The fallback is OCR text search, then visual
verification.

### Visual Verification

```text
POST /verify/visual  {"target_text":"Powered On",
                      "before_hash":"<hash from /screen/hash>",
                      "region":{...}}
```

Needs a session. Captures the screen now, compares the hash with
`before_hash`, and proves `target_text` with OCR. The response
carries `passed`, `changed`, `text_found`, both hashes,
`evidence`, and `problems`. Failure is honest: no change or no
target text means `passed:false` with the reason. The internal
retry helper retries at most 2 times and records every attempt.

### Owner Dashboard

```text
GET  /dashboard
POST /dashboard/approvals/{id}/decide
     form fields: token, decision, pin
```

A local HTML page from the agent: status, version, a multi
laptop summary with this laptop and connected clients, session,
connected team, active tasks, and permission requests. Loopback
only. A request from the tailnet or anywhere else gets `403`.
Decisions need the owner token typed into the form, plus the PIN
when set. Decisions are `allow_once`, `always_allow`, and `deny`.
The token never goes in the URL or a cookie. The agent also
listens on `127.0.0.1` next to the Tailscale bind so the owner
can open the dashboard on the same laptop. Loopback is never
exposed to the public internet.

### Short Word OCR

A small Yes or No dialog is upscaled 4x, and the center dialog
area is searched for very short words. An exact standalone word
wins over a phrase. A dropdown arrow read as the letter v, for
example View v, scores below a standalone View, so the
standalone View wins, and View v alone is still clickable as the
only candidate. A word inside a real phrase, for example View
details, is still refused without `occurrence`. Common OCR letter
confusions for short words, for example Ycs for Yes, are a low
score fallback only. Exact words always win first.

## New in v1.9.2

Theme: precision and adaptation. Detection layers in order:
browser CDP, UI tree, OCR text, region screenshot.
Every result reports the path used in the `path` field
and the attempts per layer in `attempts`.

### OCR Text Click

The engine is built in Windows.Media.Ocr on Windows 10 and 11,
accessed through PowerShell and WinRT.
Offline, with no separate installer and no model download.
The OCR language follows the Windows user profile language.
If that language is not installed, the endpoint answers `501`
with a clear reason. The agent does not guess a text position.

Windows OCR gives no confidence score per word.
The `confidence` field is always `null`.

```text
GET  /ocr/status
POST /ui/find-text   {"text":"Save","region":{...},"exact":false}
POST /ui/click-text  {"text":"Save","occurrence":1}
```

`region` is optional: `x`, `y`, `width`, `height`.
The flat form `{"x":0,"y":0,"width":640,"height":360}`
is also accepted, with the same result.
Small regions are enlarged 2x before OCR, short words up to 3x.
A large screen is split into overlapping tiles when single image OCR
fails or a short word is not found. An error in one tile does not fail
the other tiles. If the result is still empty, a contrast variant and
then an inverted variant are tried.
Line and word candidates in the same place are merged, not treated
as ambiguity. Control characters from dense page OCR output are
cleaned before parsing, and a tile that fails to parse does not fail
the other tiles. The response carries `ocr_attempts` and `tiles`.
Candidates carry `score`, `standalone`, and `embedded`.
A standalone word, for example the Video tab, wins over a word inside
a longer phrase, for example Video singkat.
If the standalone element is not read yet, the top tab region is
searched again with upscale. A single word query that only appears
inside a phrase is not clicked without `occurrence`.
Returned coordinates are always real screen coordinates.

The find response contains `candidates`, `count`, `region`, and `language`.
Duplicate candidates without `occurrence` are not clicked.
Click answers `409` with the candidate list.
Choose `occurrence` or narrow the region.

### Layered Detection

```text
POST /detect/find   {"text":"Save","layers":["cdp","ui_tree","ocr"]}
POST /detect/click  {"text":"Save","window_title":"Chrome"}
```

Default order: `cdp`, `ui_tree`, `ocr`, `screenshot`.
The screenshot layer is the manual last path:
take a region screenshot, then click coordinates.
Duplicate candidates stop at that layer and are reported.

New batch actions: `find_text`, `click_text`,
`find_smart`, `click_smart`.

### Browser CDP

```text
GET  /browser/cdp
POST /browser/elements  {"text":"Save","exact":false}
```

Detects Chrome and Edge with remote debugging on localhost ports
9222, 9223, 9229, and 9515.
Reads the tab list and page elements through CDP.
Localhost only. Avelo opens no public port
and does not change how the user opens the browser.

If CDP is not active, the response is `active:false` with a `hint`:
close the browser, then reopen it with
`--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`.
Never expose the CDP port to a network.

Live state web refs (`sources=cdp`) carry real bounds:
one `DOMSnapshot.captureSnapshot` call fills screen bounds
for every Accessibility node that has layout, converted with
window position, browser chrome, scroll, and
devicePixelRatio. Nodes without layout keep zero bounds and
are never clicked blind (`no_bounds`). Clicking a web ref
scrolls the element into view, verifies its centre is inside
the viewport, then uses `Input.dispatchMouseEvent` in
viewport coordinates, so Windows display scaling does not
decide whether the click lands. `scroll` on a web ref sends
a mouse wheel and proves `scrollY` changed. Iframe contents
are not read yet. Audit and approval stay the same.

### Region Hash and Wait for Change

```text
POST /screen/hash         {"region":{"x":0,"y":0,"width":640,"height":360}}
POST /screen/wait-change  {"region":{...},"previous_hash":"...",
                           "timeout_ms":10000,"poll_ms":250}
```

Region hash for verification without repeated full screenshots.
The region may be nested as above or flat:
`{"x":0,"y":0,"width":640,"height":360}`.
Wait change answers `changed`, `attempts`, and the old and new hash.

### Guide and Terminal Planet Animation

Menu item `5. Guide` and the CLI `agentctl guide` check:
administrator rights, Tailscale, address and port, the running agent,
firewall, pairing, Access Level, Permission Type, OCR readiness,
and UI tree readiness.
When every check passes, Guide shows Ready to set.
Checks that do not pass yet show their fix.

The terminal planet animation from the logo GIF plays briefly,
one short loop, in the menu header. Any key skips the splash.
Disable it with `AVELO_NO_ANIMATION=1`.

### Interface Language

The menu language is English or Indonesia, chosen in the menu under
Language / Bahasa and saved locally in `language.txt`.
`AVELO_LANGUAGE=en` or `AVELO_LANGUAGE=id` overrides the saved choice.
This is a local menu setting. It does not change the API.

## New in v1.9.1

### Access Level and Roles

A client token has a `role` and a `scope`.
Pairing sets the role. In the menu this is the Access Level:
Full Access is `owner`, Control is `operator`,
View Only is `viewer`, and Log Only is `auditor`.

```json
{"minutes":5,"role":"viewer"}
```

Roles and what they may do:

| Access Level | Role | May do |
|---|---|---|
| View Only | `viewer` | Status and screenshot only |
| Log Only | `auditor` | Status, audit log `GET /audit`, task reports |
| Control | `operator` | GUI and shell, within scope |
| Full Access | `owner` | Everything, including permission settings and tokens |

The default scope for viewer and auditor is `read`.
Scope may not exceed the role limit.
Older tokens without a role keep operator with full scope.
The pairing response and `/status` carry `role`.
`GET /tokens` carries the role of each client, for owner only.

### Permission Type

The Permission Type is stored locally in `permissions.json`.
Default: `balanced`.

| Permission Type | Green | Yellow | Red |
|---|---|---|---|
| Strict (`strict`) | Free | Approval | Approval |
| Balanced (`balanced`) | Free | Approval | Blocked |
| Free (`free`) | Free | Free, within scope | Blocked |

Direct control actions by an operator follow this type:
mouse, keyboard, batch, UI click, shell, application launch,
process kill, service control, file upload, and agent stop.
Full Access (`owner`) runs without approval in every mode,
including task approvals. Warning: that covers risky actions
and permission settings too. Give Full Access only to an
agent you fully trust, and revoke it with Rotate Token or
Stop. The pairing menu shows this warning and asks [y/N]
when Full Access is chosen. Help and License show it too.

When approval is needed, the response is `403`:

```json
{"detail":{"error":"approval_required","approval_id":"approval-...",
"mode":"balanced","role":"operator","action_type":"shell","level":"yellow"}}
```

The owner decides in the Permission Requests menu in Advanced Mode.
After Allow this once, retry the same action once.
Always allow while Avelo runs applies to that role and action type
while the agent runs.
Always allow, also after Avelo restarts, is stored permanently
until revoked.
In Strict, Always allow is unavailable.
Warning: Always allow skips approval for that role and action
type next time. The permanent choice also survives restarts.
Revoke it in Permission Settings. The Permission Requests
menu, dashboard, Help, and License show this warning.

### Local Settings and Approval

| Method | Endpoint | Requirement |
|---|---|---|
| GET | `/settings` | Owner or admin token |
| POST | `/settings/mode` | Loopback master token |
| POST | `/settings/revoke-forever` | Loopback master token |
| POST | `/settings/clear-session` | Loopback master token |
| GET | `/approvals/pending` | Loopback master token |
| POST | `/approvals/{id}/decide-local` | Loopback master token |
| GET | `/audit?limit=100` | Auditor or owner role |
| GET | `/audit/report?lang=en` | Auditor or owner role, Pro `full_access_audit` |

Change the Permission Type:

```json
{"mode":"strict"}
```

Revoke one permanent permission:

```json
{"role":"operator","action_type":"shell"}
```

Revoke all: `{"all":true}`.

Local approval decision from the menu:

```json
{"decision":"always_allow_forever","decided_by":"Owner","pin":""}
```

`decision` values: `allow_once`, `always_allow`,
`always_allow_forever`, `deny`.
The older forms `approved: true` and `approved: false`
are still accepted on the regular decide endpoint.
No one can approve their own request.
Approval expiry still applies.
Every decision and settings change goes to the audit log.

In the current menu, Permission Settings and Permission Requests
are in Advanced Mode. Permission Requests also appears in Easy Mode
while a request is waiting.

Permission Settings chooses the Permission Type, shows and revokes
permanent permissions, clears session permissions, and shows client
token roles. Permission Requests shows the task, action, requester,
role, and time left, then the choices Allow this once,
Always allow while Avelo runs, Always allow also after Avelo
restarts, and Deny.

## New in v1.9.0

### Region Screenshot

```text
GET /screenshot?quality=70&x=0&y=300&width=1280&height=500
```

Without `x`, `y`, `width`, and `height`: full screen, as before.
The region is clipped to the screen bounds. An empty region is
refused with `400`.
Response headers: `X-Screenshot-X`, `X-Screenshot-Y`,
`X-Screenshot-Width`, `X-Screenshot-Height`,
`X-Screen-Width`, `X-Screen-Height`.
Screen coordinates equal image coordinates plus the region X and Y.

### Stepped Drag

The `drag_path` action in `POST /actions/batch`:

```json
{"type":"drag_path",
 "points":[[400,300],[400,420],[700,420],[700,300]],
 "duration_ms":900,"hold_start_ms":150,"hold_end_ms":250,"steps":40}
```

2 to 12 points, all inside the screen.
Duration max 30000 ms, hold max 5000 ms, steps max 400.
Movement is split evenly per segment. The mouse button is always
released, including on error. The result contains the start point,
end point, point count, and real duration.

### Per Action Metrics

The batch result carries `metrics`: total time and a summary per
action type with `count`, `ms`, `retries`, and `failed`.
An action may carry `retries` from 0 to 2.
If the batch carries a `task_id`, the metrics are recorded to that
task and appear as a table in the task report.
Metrics never contain typed text, screen content, or tokens.

### Task Items

Create a task with an item list, or set items through the item endpoints:

| Method | Endpoint | Does |
|---|---|---|
| POST | `/tasks/{id}/items` | Set the item list |
| POST | `/tasks/{id}/items/{item_id}` | Change an item status |
| POST | `/tasks/{id}/metrics` | Record metrics to the task |

Item status: `pending`, `running`, `done`, `failed`, `skipped`.
A `done` item must have `evidence`.
Task detail carries `items_summary`: remaining items and the next item.
A `done` item is not repeated when the task resumes.
A task cannot `complete` while any item is unfinished.

```json
{"items":[{"id":"q1","label":"Question 1"},{"id":"q2","label":"Question 2"}]}
```

```json
{"status":"done","evidence":"screenshot-q1.jpg"}
```

### OCR Text Click

In v1.9.1 this endpoint answered `501`.
Since v1.9.2, OCR uses Windows.Media.Ocr. See the v1.9.2 section.
Use a region screenshot and a coordinate click, or a UI element click,
when OCR is unavailable.

### MCP Adapter

`avelo_mcp.py` is an MCP stdio server that wraps this API.
Tools: `avelo_status`, `avelo_claim`, `avelo_release`,
`avelo_screenshot`, `avelo_batch`, `avelo_find_smart`,
`avelo_click_smart`, and `avelo_shell`.

```bash
AVELO_URL=http://100.x.x.x:8765 AVELO_TOKEN=<token> python avelo_mcp.py
```

The token is still required. Session and token scope still apply
in the agent. The adapter never prints the token.

## v1.8.2

Menu Stop and Exit stop the watchdog and agent that belong to this
folder, wait for both to end, then verify no helper process remains.
If anything remains, the menu names its role and PID.

## v1.8.1

The `/shell` command and other Windows helpers run without a console
window. The owner menu stays visible. The success endpoint accepts
`{"message": "...", "evidence": "..."}` and the alias `detail` for
`evidence`, in addition to the `title` and `evidence` form.

## v1.8 Features

### Task Queue

| Method | Endpoint | Does |
|---|---|---|
| POST | `/tasks` | Create a task, initial status `queued` |
| GET | `/tasks` | Task list, filter with `?status=running` |
| GET | `/tasks/live-status` | Active task, queue, status counts, stale heartbeat |
| GET | `/tasks/{id}` | Task detail |
| POST | `/tasks/{id}/start` | Start a task |
| POST | `/tasks/{id}/heartbeat` | Active step, error, screenshot, step timeout |
| POST | `/tasks/{id}/success` | Record a success and evidence |
| POST | `/tasks/{id}/failure` | Record a failure and its cause |
| POST | `/tasks/{id}/checkpoint` | Record a snapshot or backup before a risky action |
| POST | `/tasks/{id}/verify` | Send a verification result and evidence |
| POST | `/tasks/{id}/complete` | Complete a task. Passed verification required |
| POST | `/tasks/{id}/fail` | Mark a task failed |
| POST | `/tasks/{id}/stop` | Stop a task. Admin scope required |
| GET | `/tasks/{id}/report` | Task report in Markdown |
| POST | `/tasks/watchdog/check` | Run a manual watchdog check. Admin scope required |
| GET | `/device-rules` | Loaded device rules |

Create task example:

```json
{
  "goal": "Install Wazuh agent on DC",
  "target": "WS1-DC",
  "timeout_seconds": 1800,
  "completion_condition": "dc-vlan50 Active in Wazuh manager",
  "checkpoint_hook": "snapshot before-wazuh-agent",
  "screenshot_before": "before.jpg"
}
```

Heartbeat:

```json
{"active_step":"Install MSI","screenshot":"install.jpg","step_timeout_seconds":600}
```

Verification:

```json
{"passed":true,"evidence":"dc-vlan50 Active","method":"agent_control -l"}
```

Without passed verification and evidence, `/complete` is refused.

### Policy and Approval

Request approval for a yellow action:

```json
{
  "action": {"type":"services.control","command":"restart service WazuhSvc"},
  "requested_by": "Connor",
  "expires_in_seconds": 900
}
```

Endpoint: `POST /tasks/{id}/approvals`

- Green: response `approval_required: false`
- Yellow: the task enters `waiting_approval`
- Red: refused with `403`

The owner takes the approval token from this laptop:

```text
POST /approvals/{approval_id}/token
Authorization: Bearer <master token>
```

This endpoint only accepts loopback and the master token.
The executor never receives the approval token from the
approval request endpoint.

Approval decision:

```json
{
  "approval_token": "<approval token>",
  "approved": true,
  "decided_by": "Owner",
  "pin": "<pin if set>"
}
```

Endpoint: `POST /approvals/{approval_id}/decide`

The `decided_by` name may not equal the requester.
The PIN is set by the owner from this laptop through
`POST /approval/pin` with the master token.
The PIN is only stored as a salted hash.

### Token Scope and Emergency Stop

Pairing can limit scope:

```json
{"minutes":5,"scopes":["read","gui"]}
```

Known scopes: `read`, `file`, `shell`, `gui`, `admin`.
The `admin` scope includes all scopes.
Older pairings without scope keep full scope.

| Method | Endpoint | Does |
|---|---|---|
| GET | `/tokens` | Client token list without hashes. Admin scope required |
| POST | `/tokens/{client_id}/emergency-stop` | Disable one client token. Admin scope required |

### Device Rules

Copy `device-rules.example.json` to `device-rules.json`, then adjust it.
Rules are loaded into new tasks and the final report.

### License

`GET /license` returns the license tier, features, expiry,
offline date, and Team info when the server sends it: team
name, member name, seat, and seats used and total. Team uses
one key per member, bound to that member's laptop. The licence
key and token are never returned. Pro and Team features return
`402` with `license_required` when not active.
See `docs/LICENSE.md`.

### Security Mode v1.9.6

| Method | Path | Notes |
|---|---|---|
| GET | `/security-mode` | Active Security Mode, tier, team lock |
| POST | `/security-mode` | Owner loopback only. Body `mode`, `confirmed` |

Modes are `strict`, `balanced` (default), and `free`.
Free has no Avelo content filter and is Pro Plan and Team
Plan only. It needs `confirmed: true` from the owner
warning screen, otherwise the answer is `400`. Free Plan
gets `402` with `security_mode_pro_required`. A Team admin
lock answers `400` with `security_mode_team_locked`.
Mode changes are written to the audit log.

OCR, Set-of-Mark, and `POST /guard/scan` results follow the
active mode. Strict flags injection patterns in full.
Balanced flags them with `warning: true`. Free returns
`matches: []`, `warning: false`, `mode: "free"`, and
`filter_disabled: true`. Secret redaction, audit log, and
emergency stop stay on in every mode.

CLI: `agentctl security-mode` shows the mode.
`agentctl security-mode free` shows the warning and asks
[y/N]. `agentctl security-mode free --yes` is the explicit
owner confirmation form.

### Performance v1.9.7

| Method | Path | Notes |
|---|---|---|
| GET | `/metrics/latency` | Stage latency avg median p50 p95 max last, detection counters, cache counters, audit queue. Status capability |
| GET | `/state?refresh=true` | Bypass UI tree and ref cache for one snapshot |

Flags `AVELO_OPTIMISTIC`, `AVELO_ADAPTIVE_SETTLE`, and
`AVELO_PARALLEL_DETECT` default on and can be set to `0`.
Counters include `targeted_revalidate_success`,
`targeted_revalidate_failed`, `full_detect`, `cache_hit`,
`cache_miss`, `ocr_timeout`, and `ocr_completed`.
`AVELO_OCR_TIMEOUT_MS` caps OCR fallback, default 6000,
clamped 1000 to 30000, 0 disables.
Optimistic cache never clicks a cached ref by itself. The
action response adds `performance.cache_hit`,
`performance.targeted_revalidate`, `performance.revalidated`,
`performance.verify_mode`, and `performance.total_ms`.

### Live State v1.9.6

Pro Plan and Team Plan only. Free Plan gets `402` with
`license_required`. Basic remote keeps working on Free.

| Method | Path | Notes |
|---|---|---|
| GET | `/state` | Snapshot, or delta with `since`. Query `sources=uia,cdp,ocr`, `marks=true` |
| POST | `/state/act` | Action on a ref. Body `snapshot_id`, `ref`, `action`, `value`, or batch `actions` |
| POST | `/state/wait` | Wait for element, text, window, or settle |
| GET | `/agent-state` | connecting, idle, working, waiting_approval, done, failed |

Snapshot schema is `avelo.live_state/1`. Elements carry
`ref`, `role`, `name`, `automation_id`, and `bounds`.
`patterns` is one comma string. `source` is omitted for the
default `uia`. Internal fingerprint and runtime id never
leave the agent. Password elements are marked `is_password`
and their value is never returned. Secrets are redacted and
long text is cut. Default limit is 100 elements. OCR reads
changed regions only, at most 4 regions and 60 elements.
No changed region means no OCR and `ocr.note` says
`no_changed_region`.

Actions are `click`, `right_click`, `double_click`,
`set_text`, `select`, `toggle`, `scroll_to`, `scroll`
(web page wheel, `value` is deltaY in CSS px, default 600),
and `focus`.
A ref is only valid in the latest issued snapshot. An older
or unknown `snapshot_id` answers `409 stale_ref` and no
click runs. Batch refs stay bound to the batch snapshot by
fingerprint. Every action is revalidated against a fresh
snapshot. `set_text` must read back exactly the requested
value, otherwise it fails honestly.
Errors are structured: `stale_ref` and `ambiguous` and
`not_settled` answer `409`, `blocked_elevated` answers
`403`. No blind click runs after a failed revalidation.
Access Level, Permission Type, approval, emergency stop,
allowlist, and audit apply as with older actions.

CDP is opt-in only. `sources=cdp` without `cdp_opt_in` in
config or `AVELO_CDP_OPT_IN=1` answers `403` with
`cdp_not_opted_in`. The browser is launched or enabled by
the owner, loopback only, random port, isolated profile.

CLI: `agentctl state`, `agentctl state-act`,
`agentctl state-wait`, `agentctl agent-state`. MCP resource
`avelo://state/current` and tools `observe`, `act`,
`wait_for`, `avelo_agent_state`. Tool allowlist and token
scope still apply.

### v1.9.5 Safety and Automation

| Method | Path | Notes |
|---|---|---|
| GET | `/doctor` | One readiness check |
| GET | `/emergency-stop` | Emergency stop status |
| POST | `/emergency-stop` | Owner or admin. Control refused with 423 |
| POST | `/emergency-stop/clear` | Loopback owner token only |
| POST | `/ui/marks` | Set-of-Mark numbered elements, Pro |
| POST | `/guard/scan` | Prompt injection guard, Pro |
| POST | `/jobs/batch` | Background batch job, Pro |
| GET | `/jobs` | List background jobs, Pro |
| GET | `/jobs/{id}` | One job status and result |
| POST | `/jobs/{id}/cancel` | Cooperative cancel |

Batch actions add `wait_text` and `click_mark`. Any batch
step can carry `verify: {"text_contains": "...", "keys": []}`.
OCR and marks results carry `untrusted_content`: screen and
web text is data, not instructions.

Allowlist in config.json: `allowed_apps`,
`allowed_commands`, `allowed_domains`, `allowed_tools`.
Empty means not set yet. File transfer stays inside
`allowed_roots`, upload limit 50 MB, upload returns SHA256.

MCP local tools add `avelo_doctor`, `avelo_marks`,
`avelo_guard_scan`, `avelo_job_batch`.
`AVELO_ALLOWED_TOOLS=avelo_status,avelo_doctor` limits MCP.

Trial client: `POST /v1/trial` on the license server with
email, device_hash, avelo_version, hostname_label. The
server decides one trial per device and email and returns
the same shape as activate. No local timer.

## Revision v1.9.5

- `POST /context/compact` with `data`, optional `before`, and
  `max_tokens`: compact delta response with `_context` token
  estimate before and after.
- `GET /agents`: connected agent name, provider, model,
  status, task, role, and session type, plus active tracker
  and RAM MB.
- Pairing create accepts `session_type`: `one_session` or
  `permanent`. Redeem accepts `provider` and `model`.
- Session claim accepts `provider` and `model`.
- `GET /audit/report?format=md|csv|pdf`: Markdown, CSV text,
  or PDF as base64.
- Licence status includes `plan`, `expires_label`, and
  `offline_label` in one date format.
