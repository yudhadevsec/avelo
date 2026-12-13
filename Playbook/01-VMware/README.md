# VMware Workstation Playbook

Version 1.0.0. Application: VMware Workstation.

This playbook lives in the GitHub repo under `Playbook/01-VMware/`.
Avelo does not download it at install time. When a task needs it,
Avelo selects it from `Playbook/catalog.json`, downloads only this
playbook, verifies its SHA256 hash, and caches it locally in
`playbooks-cache/`.

## Task Keywords

vmware, virtual machine, vm, nyalakan vm, hidupkan vm, matikan vm, snapshot, domain controller, dc, server virtual, guest

## Steps

1. Check running VMs with vmrun list first. Element: vmrun output. Detection: direct. Evidence: vmrun lists the VM path or an empty list
2. Open VMware Workstation if GUI control is needed. Element: VMware Workstation window. Detection: ui_tree. Evidence: Window title contains VMware Workstation
3. Select the target VM in the library. Element: VM name in library. Detection: ui_tree. Evidence: VM tab or summary shows the target name
4. Power on or shut down only as requested. Element: Power On button. Detection: ui_tree. Evidence: Button state changes and console appears
5. Verify the guest state before reporting done. Element: Guest console or vmrun list. Detection: direct. Evidence: vmrun list or console text proves the state

## Workflows

- Start a VM and prove it runs: Check vmrun list; Power on the target VM; Wait for the guest console or login screen. Evidence: vmrun list contains the VM; Console text or screenshot
- Take a checkpoint before a risky change: Confirm the VM name with the owner; Take a snapshot with a clear name; List snapshots to prove it exists. Evidence: Snapshot name in the list

## Success Evidence

- vmrun list output
- Console screenshot or guest text

## Safety

Direct vmrun beats GUI clicks. Never power off a VM without owner approval.

## Enriching This Playbook

Edit `playbook.json`, bump `version`, then regenerate the catalog
with `python scripts/build_playbook_catalog.py`. The catalog hash
and size must match this file or Avelo refuses the download.
