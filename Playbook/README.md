# Avelo Playbooks

Playbooks live here in the GitHub repo, one folder per application:

- `01-VMware`
- `02-Windows-Settings`
- `03-File-Explorer`
- `04-Control-Panel`
- `05-Chrome`
- `06-Firefox`
- `07-Edge`
- `08-Installer`
- `09-Cybersecurity` (Pro kit)
- `10-DevOps` (Pro kit)
- `11-Office` (Pro kit)

Each folder holds `playbook.json` with its own version, steps,
elements to find, main detection path, workflows, and success
evidence, plus a `README.md`.

## On Demand, Not All at Once

Installing Avelo does not download every playbook. The core
package stays light and carries only `catalog.json`, a small
snapshot with each playbook name, version, SHA256 hash, size,
application, and task keywords.

When a task arrives, Avelo picks the playbook it needs from the
catalog by task keywords, downloads only that playbook from the
repo or a mirror, verifies the SHA256 hash from the catalog, and
caches it locally in `playbooks-cache/`. The next task reuses the
cache. If the laptop is offline and the playbook is not cached
yet, Avelo fails honestly and says so. It does not guess steps.

The catalog itself refreshes from the repo at most once a day.
Existing 1.9.6 installs get new kits from that refresh, no new
zip needed. Delete `playbooks-cache/catalog.json` to force a
refresh now. Kit entries carry `tier: pro` in the catalog and
core entries `tier: free`. The 1.9.6 client does not enforce
the tier yet, so kits are downloadable from the public repo
until the licence server gates them.
A cached or bundled catalog is the fallback when offline, so
selection still works and only the download can fail.

Private repo access uses the same read only token as update
checks: `AVELO_GITHUB_TOKEN` or the local update config outside
the package. A mirror can be set with `AVELO_PLAYBOOK_BASE_URL`,
pointing at a folder that holds `catalog.json` and the playbook
folders. The token is never inside the package.

## Enriching Playbooks

Playbooks can grow any time without a new Avelo release:

1. Edit the folder `playbook.json` and its `README.md`.
2. Bump the playbook `version`.
3. Run `python scripts/build_playbook_catalog.py`.
4. Commit the playbook and the regenerated `catalog.json`.

Avelo refuses a download whose hash or size does not match the
catalog, so a stale catalog never installs wrong steps.
