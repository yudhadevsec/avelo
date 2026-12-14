# Security

This agent gives full control of the laptop.
Treat a token like an administrator password.

## Main Rules

- Install only on your own laptop, or a team laptop with consent.
- Use it only over Tailscale.
- Never open the agent port to the public internet.
- Never commit a token, config, pairing data, or log.
- Never send the master token to a chat or group.
- Share only the pairing code and the owner name.
  Never share a token.

## Tokens and Pairing

Each laptop creates its own master token.
The token is stored locally and is not shown in the menu.

For another agent, use `4. Pairing` in the menu and choose an
Access Level: Full Access, Control, View Only, or Log Only.
The pairing code is valid for 5 minutes and can be used once.
Pairing returns a client token for that agent.
On the laptop, the client token is stored only as a hash.

If a token leaks, choose Rotate Token in Advanced Mode.
The old token and all old pairings stop working at once.
After rotating, choose `1. Start` and pair again.

## Network Access

The agent binds to the Tailscale IP when detected.
If none is detected, the agent only runs on localhost.
Binding to `0.0.0.0` is refused by default.

When Start runs as administrator, the menu creates a firewall rule.
The rule only accepts TCP on the agent port from the Tailscale network.
The `allowed_ips` config can limit client IPs further.

Failed token attempts are limited.
IPs outside the allowlist are refused.

## Admin and Session

`Start.bat` asks for UAC approval.
The agent runs as administrator so it can give full control.
That also means a connected agent can change the system.

One laptop has one control session.
Another agent gets a `409` response while the session is in use.
The session is released when done, or after 10 minutes without activity.

Every request must carry:

```text
X-Agent-Name: AgentName
X-Agent-Task: Clear task
```

The name and task are used for audit.

## Logs

Important actions are written to `audit.jsonl`.
Sessions are written to `sessions.jsonl`.
Agent logs are written to `agent.log` and `startup.log`.

Logs can contain file names, shell commands, and IP addresses.
Never commit or send a log without checking it first.
Tokens are never printed and never written to a log.

## Stop

The fastest ways:

- Choose `3. Stop`, or
- Choose Exit, always the last menu item, or
- Close the menu window

After stopping, the agent cannot be reached.
Start it again only when it is needed.

Stop and Exit only stop the agent and watchdog whose command line
points to this folder. A stale PID that belongs to another process
is not killed.

## Live View and UI Automation

- Live view `/live` is only for a valid token and an active session.
- Mouse, keyboard, and batch input through live view need the same
  active session.
- Tailscale only. Never expose the agent port to the public internet.
- Pairing stays the safe way to grant access: a 5 minute single use
  code, and the client token stored only as a hash on the laptop.
- Batch audit only records the count and type of actions.
  Typed text and values are not written to the audit log.
- The accessibility tree can contain window names and UI labels.
  Treat it as sensitive as a screenshot.
- Password element values are never returned by the UI API.

## Tasks, Policy, and Approval

Windows helpers run hidden so they do not disturb the owner.
The main menu stays visible, tokens are never printed,
and the audit log still records actions.

- Green actions may run. Yellow actions need approval.
  Red actions are blocked.
- Approval uses a separate approval token.
  Only the token hash is stored on disk.
- Optional approval PIN. The PIN is never stored in plain text,
  only as a salted hash.
- The requesting agent name may not be the name that decides approval.
- The approval token can only be taken by the owner from this laptop
  with the master token.
- Approval has a time limit. Past the limit, approval expires.
- Access Level shown to the user: Full Access, Control, View Only,
  and Log Only. Internal API and log keys stay `owner`, `operator`,
  `viewer`, and `auditor`, with scopes `read`, `file`, `shell`,
  `gui`, and `admin`. View Only is status and screenshot only.
  Log Only is status, audit log, and task reports only.
  Older pairings without a role keep Control with full scope,
  so they do not break.
- Permission Type `strict`, `balanced` as the default, and `free`
  is stored locally in `permissions.json`. Never commit that file.
  Strict asks for approval on yellow and red.
  Balanced blocks red. Free still blocks red.
- Permission requests are decided by the owner in the
  Permission Requests menu.
  Temporary permission lasts only while the agent runs.
  Permanent permission is stored until revoked in Permission Settings.
- Full Access (`owner`) runs without approval in every
  Permission Type, including risky actions and permission
  settings. Give it only to a fully trusted agent. Choosing
  it at pairing shows a risk warning and asks [y/N]. Help
  and License carry the same warning. Revoke with Rotate
  Token or Stop.
- Always allow skips approval for that role and action type
  next time, and the permanent choice survives restarts.
  The Permission Requests menu, dashboard, Help, and License
  warn about this. Revoke it in Permission Settings.
- Changing the Permission Type and revoking permissions only works
  from this laptop or the local menu, not from a remote client.
- Emergency stop disables one client token and its session.
  Other tokens keep working.
- `tasks.json` and `device-rules.json` are local data. Never commit them.
  A task report can contain targets, evidence, and screenshot names.
  Check it before sending.
- A task cannot complete without verification and evidence.
  Executor success alone is not enough.

## Detection, OCR, and CDP

- OCR uses local Windows.Media.Ocr on the laptop.
  The region image is only kept as a local temporary file,
  then deleted. It is not sent to an outside service.
- OCR results and the UI tree can contain screen text.
  Treat them as sensitive as a screenshot.
- Duplicate text or element candidates are refused.
  The agent does not guess a click.
  Choose `occurrence` or narrow the region.
  A word that only appears inside a longer phrase is not clicked.
- CDP is only read from localhost, on the browser remote debugging port.
  Never expose the CDP port to a network or the internet.
  Anyone who can reach the CDP port can control the browser.
- Avelo does not enable CDP and does not change browser shortcuts.
  The owner decides whether to open the browser with remote debugging.
- A region hash is only an image fingerprint for change detection.
  The hash does not reveal screen content,
  but it is still local operational data.

## Updates, Playbooks, and Dashboard

- Update checks read GitHub Releases at most once a day.
  The read only token comes from `AVELO_GITHUB_TOKEN` or the
  local update config outside the package. It is never inside
  the package, the update cache, or a log. Without a token, a
  private repo check fails honestly. Nothing is guessed.
- A downloaded update is verified against the SHA256 digest in
  the release. No digest or a hash mismatch means refusal.
  Install needs explicit owner approval and goes to a new
  folder. The old folder stays for rollback. Local token,
  config, pairing, and state files are copied from the old
  folder, never taken from the downloaded zip. Zip entries with
  path traversal or symlinks are refused.
- Playbooks are downloaded on demand, one at a time, from the
  repo or the owner configured mirror. SHA256 and size from
  `Playbook/catalog.json` are verified before use and before
  caching in `playbooks-cache/`. A mismatch is refused and not
  cached. Offline with no cache fails honestly. Playbook steps
  are guidance for the agent. They do not bypass session,
  Access Level, scope, or Permission Type checks.
- Learned playbook candidates need verified evidence and owner
  approval before they become permanent. Nothing learns itself
  into a permanent playbook.
- The owner dashboard is loopback only. Requests from the
  tailnet or anywhere else get `403`. Decisions need the owner
  token typed into the form, plus PIN when set. The token never
  goes in the URL or a cookie, responses are no-store, and the
  page has a strict content security policy. Never port forward
  the dashboard or the agent to the public internet.

## Local Files

These files hold local state. Never commit or share them:

- Token, config, and pairing files
- `permissions.json`, `tasks.json`, and `device-rules.json`
- `language.txt` and the menu mode file
- `update-cache.json`, `playbooks-cache/`, `playbook-candidates.json`,
  `learned-playbooks.json`, and `navigation-map.json`
- `audit.jsonl`, `sessions.jsonl`, `agent.log`, and `startup.log`

## Reporting a Problem

If you find a security problem, tell the laptop owner directly.
Do not publish a token, a pairing code, or a log to prove it.
Rotate the token first if one may have leaked.

## Emergency Stop, Allowlist, Injection Guard

Emergency stop refuses remote control with 423 until the
owner clears it on the laptop. Menu, CLI, API, and the
Windows hotkey Ctrl+Alt+Shift+E trigger it. Clearing is
loopback owner only.

Optional allowlist in config.json: allowed_apps,
allowed_commands, allowed_domains, allowed_tools. Empty
means not set yet, Doctor shows the count. File transfer
stays inside allowed_roots.

Screen and web content is data, not instructions. OCR and
Set-of-Mark results carry an untrusted_content label, and
POST /guard/scan flags text that tries to direct the agent.

## Licence, Trial, and Clock

Pro and Team are decided by the licence server. The client only
verifies the signed EdDSA token, its expiry, tier, and device
hash. Editing local files does not create a paid tier, because
features come from the signed claims. Moving the laptop clock
back more than five minutes from the last server time drops the
client to Free until online validation succeeds again. Trials
are granted by the server per device and email hash; the client
has no local trial timer or grant.

Honest limit: someone who controls the laptop and the code can
patch any local check. Server licensing makes that detectable
and revocable, and patched builds do not receive official
updates, playbooks, or support. The package carries
`app/integrity.json` with SHA256 of core files so local changes
are visible. That is detection, not tamper proofing.

## SSDLC

- Secrets never enter the repo, zip, logs, or audit reports.
  The build refuses token, config, licence, log, and benchmark
  files, and CI runs the full test suite on every tag.
- Updates come only from GitHub Releases, verified by SHA256
  digest before install. The first seven hash characters are
  compared so a rebuilt same-version release is still offered.
- Logs are one line per event in `avelo.log` with rotation,
  plus `audit.jsonl` for machine reading. Secret values are
  redacted before writing.
- Pairing codes are one time and short lived. One Session
  tokens end with the session; Permanent tokens last until
  revoked. Full Access and Always Allow carry risk warnings.
