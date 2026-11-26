# Muse Remote Agent v1.4

Owner-authorized remote access to **your own Windows 11 PC only**, so Connor
(this AI agent, running on a Linux VM) and other agents you authorize can
use your computer from anywhere over the internet: view the screen,
move/click the mouse, type, run PowerShell commands, launch apps, and
manage files in Documents / Downloads / Desktop.

> **Security first - read this.**
> This is NOT a stealth tool. It is visible, owner-controlled, and it only
> runs when you install and start it. Every request needs a Bearer token.
> It is designed to be reached over a **private tunnel (Tailscale preferred)**,
> never exposed directly to the public internet. Closing the menu
> (option 8) stops the backend too - that is the kill-switch.
> Do not share the token in a public place. Rotate it from the menu
> (option 6) by deleting `token.txt` and starting the agent again.
> The token value is never printed on screen and never written to a log.

## What is new in v1.4

- **One launcher.** Start Menu shortcut "Muse Remote Agent" points to
  `launcher.bat`, which finds its own folder. No manual `cd`, no path hunting.
  `start_agent.bat` / `stop_agent.bat` are gone; if called they only point
  to the launcher.
- **One window.** The menu is the main process and the backend is its
  child process. Start once, Stop once. Closing the menu (option 8,
  "Exit menu (menutup menu juga menghentikan backend)") stops the backend.
- **Session lock.** One agent holds a session at a time. Claim it first
  with `POST /session/claim`. Another agent gets HTTP 409 with the holder,
  task, and start time, and must wait (retry no sooner than 60 seconds
  later, report to Yudha or Ghifari after waiting more than 10 minutes).
  Idle sessions are released automatically after 10 minutes. No auto queue.
- **Identity headers.** Every agent request should carry
  `X-Agent-Name` and `X-Agent-Task`. During transition, requests without
  headers are still accepted but logged as "unknown".
- **Menu, 8 options.** 1 Start, 2 Stop, 3 Check status, 4 Lihat sesi,
  5 Hentikan sesi, 6 Lokasi token dan rotate token, 7 Show Tailscale IP,
  8 Exit menu (menutup menu juga menghentikan backend). Plain text only,
  no emoji, no logo, no em dash. The header always shows status, active
  session, Tailscale IP, and port. Every failure explains what happened,
  why, and the next step. The menu never closes itself on error.

## Session protocol (standard for all agents)

| Endpoint | Use |
|---|---|
| `POST /session/claim` | Claim the session. 200 when free, 409 with holder/task/started_at when busy. Body: `{"agent": "Connor", "task": "DevOps M05-M07"}` |
| `POST /session/release` | Release your session. Body: `{"agent": "Connor", "reason": "tugas selesai"}`. The owner releases any session from menu option 5. |
| `POST /session/heartbeat` | Holder heartbeat, at least every 5 minutes. Any normal request also counts as activity. |
| `GET /sessions` | Active session plus the last 20 sessions in history. |
| `GET /status` | Now includes a `session` field (active, agent, task, started_at, last_active_at, idle_seconds). |

Session claim is required for: `POST /mouse`, `/keyboard`, `/shell`,
`/apps/launch`, `/files/upload`. Token only is enough for:
`GET /status`, `/screenshot`, `/files`, `/files/download`.
Sessions are logged to `windows_agent\sessions.jsonl`, one JSON line
per event (claim, heartbeat, release, busy, idle timeout, owner stop).

## What it can do

| Feature | Endpoint |
|---|---|
| Status (OS, uptime, screen size, session) | `GET /status` |
| Screenshot (JPEG, token only, no claim needed) | `GET /screenshot` |
| Mouse move / click / scroll / drag (Win32, no pynput) | `POST /mouse` |
| Keyboard type / hotkeys | `POST /keyboard` |
| PowerShell command (logged, timeout, blocked destructive patterns) | `POST /shell` |
| Launch app | `POST /apps/launch` |
| List / download / upload files (allowed roots only) | `GET/POST /files` |
| Live screen stream (~2 fps) + input | `WebSocket /live` |
| Control panel (open in any browser) | `dashboard/index.html` |

## What it cannot do

- It cannot run without you installing Python and starting it on the PC.
- It cannot bypass Windows login / UAC prompts - those still need you.
- It cannot reach the PC if the PC is off, asleep, or offline.
- It cannot let two agents control the PC at the same time - the second
  one waits for the session.
- It cannot revoke one agent alone: the token is still shared by all
  agents. Revoking the token stops every agent.
- It cannot survive a VM reset on Connor's side: Connor's Linux VM is
  ephemeral, so after a reset the Tailscale connection from Connor's side
  must be re-established. The agent on your PC keeps working.

## Setup - the steps you must do on your PC

### Step 1 - Install Python 3.11+
Download from https://www.python.org/downloads/ (Windows installer).
**Tick "Add python.exe to PATH"** during install. Verify in PowerShell:
```powershell
python --version   # should be 3.11 or newer
```

### Step 2 - Install the agent
Unzip `connor-remote-agent-v1.4.zip`. In PowerShell, run:
```powershell
cd <unzipped folder>\install
.\install_windows11.ps1
```
If it finds a v1.3 install in the same folder, it backs it up to
`windows_agent-backup-v1.3` first and keeps the existing `token.txt`
(it is not overwritten). It creates a venv, installs requirements, and
creates a Start Menu shortcut "Muse Remote Agent". If it asks about
auto-start, answer **N** unless you want it to start at sign-in.
The token value is never printed; it lives in `windows_agent\token.txt`.

### Step 3 - Set up the secure tunnel (Tailscale, preferred)
1. Install Tailscale on your PC: https://tailscale.com/download - sign in.
2. On Connor's side, Connor installs Tailscale on his Linux VM and signs
   in to the **same Tailscale account / tailnet** as you.
3. Find your PC's Tailscale IP: on the PC, run `tailscale ip -4`
   (looks like `100.64.x.x`). That IP is only reachable inside your tailnet.

### Step 4 - Share the connection details with Connor
Send Connor, over a private chat (not public, never in a group chat):
- Your PC's Tailscale IP, e.g. `100.64.12.34`
- The token from `windows_agent\token.txt`

Connor will connect to `http://100.64.12.34:8765/status` with that token,
then claim a session before doing anything that changes the PC.

### Step 5 - Start the agent and test
1. Start it from the Start Menu ("Muse Remote Agent") - the menu opens
   in one window. Press 1 to start the backend.
2. Test from the PC browser: `http://127.0.0.1:8765/status` with the token.
3. Open `dashboard/index.html` in a browser, enter the Tailscale URL +
   token, click **Connect / Status**, then **Start live stream**.

## Kill-switch / stop / uninstall

- **Instant stop:** close the menu (option 8), or press 2 in the menu,
  or press Ctrl+C in the agent console.
- **Remove auto-start + token:** run `install\uninstall.ps1` - it stops the
  agent, removes the startup task and shortcut, and deletes the token.
  After that, the old token is useless and no agent can connect.
- **Rotate the token:** menu option 6, answer "ya" - it stops the agent,
  deletes `windows_agent\token.txt`, starts it again. A new token is
  generated. Do not send the new token in chat.

## Files in this project

```
connor-remote-agent-v1.4/
├── windows_agent/
│   ├── agent.py            # FastAPI agent (all endpoints, auth, session lock, logging)
│   ├── menu.ps1            # CLI menu, 8 options, one window, backend as child process
│   ├── launcher.bat        # single launcher (Start Menu shortcut target)
│   ├── start_agent.bat     # v1.4 stub: points to the launcher, does not start anything
│   ├── stop_agent.bat      # v1.4 stub: points to the menu, does not stop anything
│   ├── requirements.txt    # fastapi, uvicorn, mss, Pillow, ...
│   └── config.example.yaml # documented settings / env vars
├── dashboard/
│   └── index.html          # single-file control panel (no build step)
├── install/
│   ├── install_windows11.ps1   # installer (venv, deps, token, shortcut, v1.3 backup)
│   └── uninstall.ps1           # kill-switch + full removal
├── README.md               # this file
└── CHANGELOG.md            # version history
```

## Security notes for the owner

- Default bind is `127.0.0.1` - the agent only listens on localhost.
  Tailscale reaches it from localhost; nothing else can.
  `CONNOR_AGENT_HOST=0.0.0.0` is set by the menu before launching the
  backend, only so Tailscale can reach it. It does not open a public port.
  Note: the product name changed to Muse Remote Agent in v1.4, but the
  environment variable name `CONNOR_AGENT_HOST` is unchanged for
  compatibility with v1.3.
- File access is scoped to Documents / Downloads / Desktop by default
  (`CONNOR_ALLOWED_ROOTS`). Paths outside those roots are refused (403).
- Shell commands are logged to `windows_agent\agent.log`, and a small
  blocklist in `agent.py` (`BLOCKED_SHELL`) refuses destructive patterns
  such as `format`, `bcdedit`, and forced shutdown. Edit it only if you
  explicitly want those commands.
- There is no persistence, no credential harvesting, no hidden startup.
  Everything the agent does is in `agent.py` - read it before you run it.

## Tested / not tested

- **Tested on Linux (this VM):** `py_compile` on `agent.py`,
  `/status` 401 without token and 200 with token, session claim 200,
  second agent claim 409 with holder/task/started_at, `/shell` without
  a claim 409, `/screenshot` with token only 200, release then re-claim
  works, idle timeout logic unit-checked (600 seconds). Mouse/keyboard
  return 501 on Linux as expected (Windows-only, guarded).
- **NOT tested on real Windows 11 yet:** the menu, the launcher, the
  Start Menu shortcut, and mouse/keyboard on a real PC. Test Step 5 on
  the PC and report any error - the agent logs it to `agent.log`.
  Mouse drag in Packet Tracer is still untested.
