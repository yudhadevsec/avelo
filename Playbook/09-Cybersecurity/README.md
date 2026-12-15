# Cybersecurity Kit Playbook

Version 1.0.0. Application: Windows Security Audit. Tier: pro.

This playbook lives in the GitHub repo under `Playbook/09-Cybersecurity/`.
Avelo 1.9.6 downloads it on demand from `Playbook/catalog.json`,
verifies its SHA256 hash, and caches it locally. No new zip needed.

## Task Keywords

audit keamanan, proses mencurigakan, suspicious process, audit proses, service mencurigakan, user lokal, grup admin, local users, admin group, koneksi jaringan aktif, active connections, netstat, bukti insiden, incident evidence, incident response, threat hunting, cek keamanan laptop, security audit

## Steps

1. Confirm the audit scope and owner approval before collecting anything. Element: Owner confirmation. Detection: direct. Evidence: Scope and target machine are stated in the report
2. List running processes with path, CPU, and memory, read-only. Element: Process list output. Detection: direct. Evidence: Top processes with executable paths are listed
3. List running services and their start type, read-only. Element: Service list output. Detection: direct. Evidence: Running services are listed with status
4. List local users and Administrators group members, read-only. Element: Local user and group output. Detection: direct. Evidence: User names and admin members are listed, no credentials read
5. List active TCP connections with owning process, read-only. Element: Connection list output. Detection: direct. Evidence: Remote address, port, state, and process are listed
6. Collect basic incident evidence: time, hostname, findings, and screenshots of relevant windows. Element: Evidence notes. Detection: ui_tree. Evidence: Timestamped findings list exists
7. Report findings with evidence and recommended next steps, change nothing. Element: Audit report. Detection: direct. Evidence: Report separates facts from suspicion

## Workflows

- Audit suspicious processes and services: List top processes with paths; List running services; Flag unsigned or unknown-path entries for owner review. Evidence: Process and service lists; Flagged entries with reasons
- Audit local users and admin group: List local users; List Administrators members; Compare against owner-known accounts. Evidence: User and admin lists; Unknown accounts flagged
- Check active network connections: List established TCP connections; Map each connection to its process; Flag unknown remote addresses for owner review. Evidence: Connection table with process names
- Collect basic incident evidence: Record time and hostname; Save process, service, user, and connection lists; Screenshot relevant windows. Evidence: Timestamped evidence bundle list

## Success Evidence

- Process, service, user, and connection lists
- Timestamped findings with flagged items
- No configuration changed

## Safety

Read-only audit. Never kill a process, change configuration, disable antivirus, or read credentials without explicit owner approval.
