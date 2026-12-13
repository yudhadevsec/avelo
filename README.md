[English](README.md) | [Bahasa Indonesia](README.id.md)

![Avelo](assets/avelo-banner.png)

# Avelo

Secure, flexible, lightweight autonomous remote agent.

Avelo lets an approved agent control a Windows laptop over Tailscale:
screenshot, mouse, keyboard, shell, files, and a task queue in one agent.
No installer. No separate GUI. Python is bundled in the release package.

Version 1.9.2. Previously named Agent Remote Controller.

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
- Pairing code and countdown timer in a clear table, both in bold.
  The timer stops when the code is used, expires, or a key is pressed
- A short planet logo splash in the center of the terminal, then a
  small logo stays in the menu. The background follows the terminal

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

Easy Mode is the default:

1. Start
2. Status
3. Stop
4. Pairing
5. Guide
6. Language / Bahasa
7. Advanced Mode
8. Exit

If a permission request is waiting, Permission Requests also appears
in Easy Mode, before Language / Bahasa.

Advanced Mode keeps items 1 to 5 the same and adds:

6. Logs
7. Permission Settings
8. Permission Requests
9. Rotate Token
10. Language / Bahasa
11. Easy Mode
12. Exit

Exit is always last. The chosen mode is saved locally.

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
Temporary permission lasts only while Avelo runs.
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

## Benchmarks

Measured on real Windows laptops, 13 December 2026. Honest numbers,
including failures:

- OCR text click on Yudha's laptop: 10 of 10 targets on the first
  attempt, OCR language en-GB. Earlier runs on the same path scored
  8 of 10, then 9 of 10, before the final fixes. The first run on
  Pasha's laptop scored 5 of 10, which drove those fixes.
- Brutal benchmark on Yudha's laptop, a different flow across
  Explorer and Chrome and Firefox: 13 of 15 visible OCR text clicks
  on the first attempt. The two misses were the short word Yes,
  not found, and a second View read as part of a phrase.
  The run stopped early when the service restarted, so Settings,
  Control Panel, Notepad, Calculator, and a clean session release
  were not tested in that run.
- Region screenshot on Pasha's laptop in v1.9.1: 44% faster and
  88% smaller than a full screen screenshot.

## Security

- Bind only to Tailscale or localhost. Never expose Avelo to the internet.
- Every endpoint needs a token. Control actions need a session claim.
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
- [RELEASE-NOTES-v1.9.2.md](RELEASE-NOTES-v1.9.2.md): this release
- [LICENSE](LICENSE): Apache License 2.0

## License

Apache License 2.0. Copyright 2026 Yudha Pratama.
See [LICENSE](LICENSE).
