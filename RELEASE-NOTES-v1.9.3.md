# Avelo v1.9.3 Release Notes

Update notification, on demand playbooks, navigation map, visual
verification, short word OCR fixes, and an owner dashboard.
The core package stays light.

## Update Notification

- The menu checks GitHub Releases when it opens, at most once a
  day, with a local cache in `update-cache.json`.
- A newer version shows the current version, the latest
  version, how far behind the current version is in days,
  months, or years, and a short what's new summary from the
  release notes. It offers Download, Later, and Skip this
  version, in English or Indonesia.
- Download verifies SHA256 from the release digest. A release
  without a digest is refused. A hash mismatch is refused.
- Install needs explicit owner approval. The new version goes to
  a new folder next to the old one. The old folder stays
  untouched for rollback. Pairing, settings, and other local
  files are copied from the old folder, never from the zip.
  Stop the old Avelo, then open `Start.bat` in the new folder.
- While the repo is private, the check needs a read only GitHub
  token from
  `AVELO_GITHUB_TOKEN` or the local update config outside the
  package, `%LOCALAPPDATA%\Avelo\update.json` with a
  `github_token` field. Without a token the check fails honestly
  with a simple message. The token is never in the package, the
  cache, or a log.
- `AVELO_NO_UPDATE_CHECK=1` turns the menu check off.
  Advanced Mode has Check for Updates. CLI: `agentctl update`.
- Version switcher: choose an older or newer release from
  GitHub. Installed and latest versions are marked, downgrade
  shows a clear warning, y/N is asked before download and
  before install, SHA256 is verified, install goes to a new
  folder, and the current folder stays for rollback.
- Hierarchical menu sessions: playbooks, updates, permission
  settings and requests, Guide, language, and mode are submenus
  with breadcrumb and session separator. Back returns one level
  to the parent menu with context intact, never straight to the
  main menu.
- Custom playbooks: write your own declarative JSON or YAML
  playbook, IaC style, tune elements and detection paths for
  your applications, validate it, and import it into the local
  `custom-playbooks/` folder. A valid custom playbook wins
  over a core playbook with the same id. Secret fields are
  refused and permissions cannot be raised by a playbook.
  Example, schema, and full documentation included.
- GitHub Actions `.github/workflows/release.yml` runs on a `v*`
  tag: tests, playbook catalog check, bundled runtime build,
  zip build, SHA256 file, release publish.

## Playbooks On Demand

- Repo folder `Playbook/` holds one folder per application:
  `01-VMware`, `02-Windows-Settings`, `03-File-Explorer`,
  `04-Control-Panel`, `05-Chrome`, `06-Firefox`, `07-Edge`,
  `08-Installer`. Each has `playbook.json` with its own version,
  steps, elements to find, main detection path, workflows, and
  success evidence, plus a `README.md`.
- Installing Avelo downloads no playbook. The package carries
  only `Playbook/catalog.json`: name, version, SHA256, size,
  application, and task keywords per playbook.
- Avelo selects the playbook a task needs from the catalog,
  downloads only that one from the repo or the
  `AVELO_PLAYBOOK_BASE_URL` mirror, verifies SHA256 and size,
  and caches it in `playbooks-cache/`. The catalog refreshes at
  most once a day, with cached or bundled snapshot offline.
- Offline with no cache fails honestly. Steps are never guessed.
  A hash mismatch is refused and not cached.
- Playbooks can be enriched any time without a new Avelo
  release: edit the folder, bump its version, run
  `python scripts/build_playbook_catalog.py`, commit.
- API: `GET /playbooks`, `GET /playbooks/select`,
  `POST /playbooks/ensure`, `GET /playbooks/{id}`.
  CLI: `agentctl playbooks`, `agentctl playbooks vmware`,
  `agentctl playbooks --task "nyalakan virtual machine DC"`.
- Automatic learning stays separate. A verified success with
  evidence becomes a candidate. The owner approves or rejects it
  in the Playbooks menu before it becomes permanent.

## Navigation Map

- Successful menu paths are recorded per application in
  `navigation-map.json`. The fastest successful path is reused
  first. A failed path drops in rank.
- When an element changes, the fallback is OCR text search, then
  visual verification.
- API: `GET /navigation/plan`, `POST /navigation/record`.

## Visual Verification

- Before and after screenshot hash, OCR target text, at most
  2 retries, honest failure with evidence.
- API: `POST /verify/visual` with `target_text` and
  `before_hash` from `POST /screen/hash`.

## Short Word OCR Fixes

- Yes and No: small dialogs upscale 4x, the center dialog area
  is searched for very short words, and common OCR letter
  confusions such as Ycs for Yes are a low score fallback.
  Exact words always win first.
- View: a dropdown arrow read as the letter v, View v, is button
  decoration. A standalone View wins over View v, View v alone
  is clickable, and View inside a real phrase such as View
  details is still refused without `occurrence`.

## Owner Dashboard

- Advanced Mode, Owner Dashboard, opens
  `http://127.0.0.1:8765/dashboard` on this laptop: status,
  version, session, connected team, active tasks, and
  permission requests.
- Approve or deny needs the owner token typed into the form,
  plus PIN when set. Loopback only, never public, token never
  in the URL or a cookie.
- The agent also listens on `127.0.0.1` next to the Tailscale
  bind so owner local pages work on the same laptop.

## Menu and Language

- Advanced Mode adds Check for Updates, Playbooks, and Owner
  Dashboard. Easy Mode is unchanged. Numbers 1 to 5 stay the
  same in both modes, Exit is always last.
- English and Indonesia strings cover the update prompt,
  playbooks, and dashboard. Capitalization is tidy. No em dash
  in the menu or documents.

## Package

- Built by `scripts/build_release.py`. The zip contains the
  menu, agent, modules, assets, documents, tests, workflow,
  bundled runtime, and only `Playbook/catalog.json` plus
  `Playbook/README.md` from the playbook folders.
- No token, config, state, log, cache, or local owner file is
  inside the zip. The build refuses if one is detected.

## Needs Verification on a Real Windows Laptop

- Update check with a real read only token against the private
  repo, download, digest verification, install to a new folder,
  and rollback by opening the old folder.
- Playbook on demand download from the private repo or mirror,
  cache reuse, and offline behavior with and without cache.
- Dashboard in a real browser on the laptop, approve and deny
  with owner token and PIN.
- Yes dialog OCR and View dropdown OCR on the real screen.
- GitHub Actions release run on the first `v1.9.3` tag. The
  workflow is written but not yet run.
