
## Update notification idea, 2026-12-13

Yudha idea, saved for later. Avelo checks GitHub Releases for a newer version, shows a menu notification with Download, Later, Skip this version, verifies SHA256, installs only with owner approval, keeps rollback. GitHub Actions builds, tests, hashes, and publishes releases. Private repo needs a read-only token or a public version file, token never embedded in zip. Target v1.9.3. Opening the repo to public is deferred, save the idea first.

## Done in v1.9.3, 2026-12-13

The update notification idea above is built in v1.9.3: daily
cached GitHub Releases check, Download, Later, Skip this version,
SHA256 digest verification, owner approved install to a new
folder with the old folder as rollback, and a GitHub Actions
release workflow. The repo stays private, so the check needs a
read only token outside the package and fails honestly without
one. Playbooks also moved to repo folders under `Playbook/` with
on demand download per task, local cache, and hash verification.
