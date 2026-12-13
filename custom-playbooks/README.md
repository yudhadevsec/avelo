# Custom Playbooks

Put your own playbooks in this folder as `.yaml`, `.yml`, or
`.json` files. Avelo loads valid custom playbooks before the
core catalog, so your tuning wins for the same playbook id.

Start from `example-notepad.yaml`, then validate and import:

```text
agentctl playbooks --validate custom-playbooks/example-notepad.yaml
agentctl playbooks --import path/to/my-playbook.yaml
agentctl playbooks --custom
```

Full format: `docs/CUSTOM-PLAYBOOKS.md`. Indonesian summary:
`docs/CUSTOM-PLAYBOOKS.id.md`.

Never put a password, token, secret, or OTP in a playbook.
Validation refuses secret fields.
