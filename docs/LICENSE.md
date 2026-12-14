# Avelo License

Avelo works without a key as **Free**. A licence key unlocks
**Pro** or **Team** through the license server at
`https://licenseavelo.tamadev.biz.id`.

## Tiers

Free, without a key:

- Basic Remote. View the screen and control mouse and keyboard.
- Basic Pairing. Connect an agent with a one-time code.
- Core Playbooks. Built-in guides for common apps, downloaded
  when needed.

Pro adds:

- OCR Text Click. Find text on screen, then click that text.
- Layered Detection. Find elements by UI tree, OCR, then region
  screenshot.
- Custom Playbooks. Create, validate, and import your own
  playbooks.
- Owner Dashboard. Watch status, tasks, and permissions on a
  local page.
- Priority Updates. Check for updates and switch versions from
  the menu.
- Full Access Audit. A full record of agent actions and
  permission decisions.

Team adds Team Playbooks, to share playbooks for team work.
Team uses one key per member, bound to that member's laptop.
When the server sends team name, member name, seat, and seats
used and total, the License menu shows them. Shared playbooks
live in `team-playbooks/`, or in the folder named by
`AVELO_TEAM_PLAYBOOKS` when the team shares one folder.

The License menu lists each active feature with its explanation.
Pro features that are not active yet have a bright purple
star PRO label, Team features a bright orange star TEAM label.
The labels disappear once the features are active.

A tester trial is Pro for 30 days on one laptop. After the trial,
or if a key is revoked, Avelo returns to Free. Data and pairing
are not deleted.

## Activate

Open the **License** menu in Easy Mode or Advanced Mode, choose
**Enter licence key**, and paste the key. The format is
`AVELO-XXXX-XXXX-XXXX`. Paste or type it with or without strips,
with spaces, in lower or upper case: strips appear automatically
between groups, one star shows per character with a count like
`(17/17)`, and the key itself is never shown. A wrong length is
refused locally with the count entered, nothing is sent. Or run:

```text
agentctl license activate
```

The key is bound to this laptop. The same key on another laptop
is refused. Use **Unbind this laptop** in the License menu, or
`agentctl license deactivate`, before moving the key.

## How it works

- Avelo sends only a hash of the laptop identity, never raw
  machine data.
- The server returns a signed token. Avelo verifies the signature
  locally with a bundled public key and refuses a bad signature,
  an expired token, an unknown tier, or a token bound to another
  laptop.
- Avelo validates online at start and periodically. Offline, Pro
  keeps working until the offline date shown in the License menu,
  then returns to Free until it can validate online again.
- The key and token live in your user config folder
  (`%LOCALAPPDATA%\Avelo\license.json` on Windows), outside the
  install folder, so a zip update does not overwrite them.
- The key and token are never shown in the menu, status, or logs.

## Check status

```text
agentctl license
```

The License menu shows the tier, features, expiry, offline date,
and the bound laptop.
The header shows Account Free, Pro in bright purple, or Team in bright orange. Pro menu items are marked ★ PRO and the label disappears once active. Choosing one as Free shows a Pro only message and the next step. If the server sends an owner name, the menu greets that name after activation. The name stays local and is not in the API license status.

Pro Trial: License menu option 4, or
`agentctl license trial --email you@example.com`.
The client sends email and device hash to
`POST /v1/trial`. The server decides one trial per device
and email. There is no local timer. If the server does not
offer trial yet, the client reports `trial_unavailable`.
