# Changelog - Muse Remote Agent

## v1.4 - session lock, single launcher, 8-option menu (built 26 Nov 2026)
- All 7 decisions approved by Yudha on 26 Nov 2026, spec updated.
  Session lock approved: one holder at a time, others get 409, retry
  no sooner than 60 seconds later, report to Yudha or Ghifari after
  waiting more than 10 minutes.
- Identity headers X-Agent-Name and X-Agent-Task approved as mandatory.
  During transition, requests without headers are still accepted but
  logged as unknown. Rejecting headerless requests after the transition
  will be decided by Ghifari once all agents use the headers.
- Launcher name changed from "Connor Remote Agent" to "Muse Remote Agent" by Yudha on 26 Nov 2026, after the initial approval.
- Idle timeout 10 minutes, then the session is released automatically.
- No auto queue. Rejected agents wait on their own and report after
  10 minutes.
- Session claim required for: mouse, keyboard, shell, apps/launch,
  files/upload. Token only is enough for status, screenshot, and
  files list. Screenshot stays viewable by any token holder without
  a session claim, accepted as existing v1.3 behavior.
- Menu option 8 fixed: closing the menu also stops the backend.
  Old text "Exit menu (agent tetap jalan)" was wrong and contradicted
  the approved behavior. New text: "Exit menu (menutup menu juga
  menghentikan backend)". Fixed in the spec menu example (section 5)
  and in decision 7 (section 10).
- Token: Yudha will rotate the v1.3 token before migration, since it
  appeared in chat on 25 Nov 2026. Wait for the rotation before
  migrating, or migrate and rotate right after, as spec step 2 allows.
- Built 26 Nov 2026 from the approved spec, in a new folder
  connor-remote-agent-v1.4 (v1.3 kept untouched as rollback backup).
  Tested on the Linux VM only, see README.md "Tested / not tested".
  Not yet tested on real Windows 11.
- Single launcher: launcher.bat finds its own folder, Start Menu
  shortcut "Muse Remote Agent" points to it. start_agent.bat and
  stop_agent.bat are stubs that only point to the launcher / menu.
  menu.bat is removed.
- One window: the menu is the main process, the backend is its child
  process (python.exe, WindowStyle Hidden, output to agent.log).
  CONNOR_AGENT_HOST=0.0.0.0 is set before launch. Option 8 text is
  "Exit menu (menutup menu juga menghentikan backend)" and closing
  the menu stops the backend.
- Menu now has 8 options: Start, Stop, Check status, Lihat sesi,
  Hentikan sesi, Lokasi token dan rotate token, Show Tailscale IP,
  Exit menu. Header always shows status, active session, Tailscale
  IP, and port. Port-in-use shows the PID and offers to stop it.
  Menu never closes itself on error; status checks time out in 10s.
- Session protocol: POST /session/claim, /session/release,
  /session/heartbeat, GET /sessions, GET /status with session field.
  Idle timeout 600s, heartbeat at least every 5 minutes, no queue.
  Claim required for mouse, keyboard, shell, apps/launch, upload.
  Token only for status, screenshot, files list, files download.
  Sessions logged to sessions.jsonl. Installer backs up v1.3 to
  windows_agent-backup-v1.3 and never prints the token value.
- Token: Yudha rotated the v1.3 token himself on 26 Nov 2026 before
  this build. The new token is not in this package and is never
  requested, used, or recorded by Connor.

## v1.3 - mouse fixed, menu Start fixed
- Mouse/keyboard: removed pynput completely. Input now uses Win32 user32
  via ctypes: SetCursorPos, mouse_event, keybd_event. No listener thread,
  no background thread, so a mouse move cannot hang the agent.
  Why: on 24 Nov 2026 a /mouse move via pynput timed out after 30 seconds
  and the agent stopped answering even /status. Yudha had to stop it.
- Mouse: added drag support. POST /mouse with x, y, drag_x, drag_y holds
  the left button and moves in 20 steps, so Packet Tracer sees a drag.
- Menu Start: was 2 seconds fixed wait, no log, pythonw hid the error.
  Now polls /status for up to 10 seconds, redirects agent output to
  agent.log / agent-error.log, and prints the last log lines on failure.
- requirements.txt: pynput removed. No new package needed for input.
- Tested on Linux VM: py_compile OK, agent /status 401 without token,
  200 with token, /mouse and /keyboard return 501 on Linux as expected
  (Windows-only, guarded). Mouse drag and menu Start on real Windows 11
  still need a PC test - that is the point of this release.
