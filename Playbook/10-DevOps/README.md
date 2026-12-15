# DevOps Kit Playbook

Version 1.0.0. Application: Docker and Windows Services. Tier: pro.

This playbook lives in the GitHub repo under `Playbook/10-DevOps/`.
Avelo 1.9.6 downloads it on demand from `Playbook/catalog.json`,
verifies its SHA256 hash, and caches it locally. No new zip needed.

## Task Keywords

cek docker, docker, container, cek container, service windows, windows service, log aplikasi, application log, event log, cek disk, disk space, resource, cpu ram, status deployment, deployment, cek server lokal, health check

## Steps

1. Check Docker engine and running containers, read-only. Element: docker ps output. Detection: direct. Evidence: Container names, images, and status are listed or Docker absence is proven
2. Check relevant Windows services status, read-only. Element: Service status output. Detection: direct. Evidence: Service name, status, and start type are listed
3. Read recent application log errors, read-only. Element: Event log or app log output. Detection: direct. Evidence: Recent error entries with timestamps are listed
4. Check disk free space and top resource use, read-only. Element: Disk and process output. Detection: direct. Evidence: Free space per drive and top CPU or RAM processes are listed
5. Check local deployment status: listening ports and health endpoint if the owner gave one. Element: Port and health output. Detection: direct. Evidence: Listening ports and health result are listed
6. Report status per item with evidence, restart nothing without owner approval. Element: DevOps status report. Detection: direct. Evidence: Each item is marked healthy, warning, or down with evidence

## Workflows

- Check Docker and containers: Run docker ps; Note exited or restarting containers; Read last log lines of a failing container if asked. Evidence: Container status list
- Check services, logs, disk, and resources: List service status; Read recent error logs; Report disk free space and top processes. Evidence: Service, log, and disk outputs
- Check local deployment: List listening ports; Call the owner-provided health endpoint; Report status without restarting anything. Evidence: Port list and health response

## Success Evidence

- Container and service status lists
- Recent log errors with timestamps
- Disk and resource numbers
- No service restarted without approval

## Safety

Read-only checks first. Never restart a service or container, prune Docker, or delete logs without explicit owner approval.
