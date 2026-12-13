# Custom Playbooks

Custom playbooks let you tune how Avelo works in your own
applications, in a declarative JSON or YAML file, like
infrastructure as code. You describe the goal, the elements,
the detection path, and the proof of success. Avelo follows the
playbook and verifies the result. A valid custom playbook wins
over a core playbook with the same id, because your tuning is
meant to override the default.

Indonesian summary: [CUSTOM-PLAYBOOKS.id.md](CUSTOM-PLAYBOOKS.id.md)

## Create One From Zero

1. Copy the example:

   ```text
   custom-playbooks/example-notepad.yaml
   ```

   JSON form: `Playbook/examples/custom-playbook.json` in the
   repo. YAML form: `Playbook/examples/custom-playbook.yaml`.

2. Change `metadata.id`, `metadata.name`, `metadata.app`, the
   keywords, and the steps for your application.

3. Validate the file:

   ```text
   agentctl playbooks --validate my-playbook.yaml
   ```

4. Import it into your local custom playbook folder:

   ```text
   agentctl playbooks --import my-playbook.yaml
   agentctl playbooks --custom
   ```

   Import refuses to overwrite an existing playbook. Add
   `--overwrite` only when you mean to replace it.

5. Or edit files directly in `custom-playbooks/` next to Avelo.
   Set `AVELO_CUSTOM_PLAYBOOKS` to use another folder. The menu
   has the same flow: Advanced Mode, Playbooks, My custom
   playbooks, Validate or Import. Custom playbooks are copied
   to the new folder when Avelo updates, so your tuning
   survives an update.

## Structure

```yaml
apiVersion: avelo.dev/v1
kind: Playbook
metadata:
  id: my-app
  name: My App
  version: 1.0.0
  app: My App
  description: What this playbook is for.
  author: Your Name
spec:
  aliases: [my app]
  keywords: [my app, open my app]
  window_titles: [My App]
  launch:
    command: my-app.exe
    direct_first: ""
  detection_order: [ui_tree, ocr, region_screenshot]
  tuning:
    preferred_detection: ui_tree
    retry: 2
    timeout_seconds: 60
  steps:
    - id: open
      action: Open My App
      element: My App window
      detection: ui_tree
      evidence: Window title contains My App
    - id: verify
      action: Verify before reporting done
      element: Main content
      detection: ocr
      evidence: OCR reads the expected text
  workflows:
    - name: Main workflow
      steps: [Open My App, Verify the result]
      evidence: [Screenshot or OCR text]
  success_evidence: [Screenshot, OCR text]
  notes: Ask the owner before destructive actions.
```

JSON uses the same fields. The machine readable schema is
`Playbook/playbook.schema.json`. The older flat format without
`metadata` and `spec` is still accepted.

## Required And Optional Fields

Required:

| Field | Meaning |
|---|---|
| `apiVersion` | Always `avelo.dev/v1` |
| `kind` | Always `Playbook` |
| `metadata.id` | Lowercase letters, numbers, hyphens |
| `metadata.name` | Display name |
| `metadata.version` | `x.y.z`, for example `1.0.0` |
| `metadata.app` | Application name |
| `spec.detection_order` | Detection paths, best first |
| `spec.steps` | At least one step |
| `spec.success_evidence` | Proof that the task worked |

Every step requires `id` (unique), `action`, `element`,
`detection`, and `evidence`.

Optional: `metadata.description`, `metadata.author`,
`spec.aliases`, `spec.keywords`, `spec.window_titles`,
`spec.launch`, `spec.tuning`, `spec.workflows`, `spec.notes`.

Keywords and aliases decide when Avelo selects your playbook
from a task. Use the words you actually say in tasks, in
English and Indonesia if both are used.

## Detection Paths And Element Tuning

| Path | Use it for |
|---|---|
| `direct` | Official API, CLI, SSH, WinRM, vmrun |
| `cdp` | Chrome or Edge with local DevTools |
| `ui_tree` | Windows buttons, fields, menus |
| `ocr` | Visible text on screen |
| `region_screenshot` | Small screen area, last resort |
| `screenshot` | Full screen, last resort |

Tuning rules that work:

- Put the most reliable path first in `detection_order`.
  Direct beats GUI. UI tree beats OCR. OCR beats guessing
  coordinates.
- Name elements exactly as they appear on screen. Exact
  standalone text beats a phrase that contains the word.
- One action per step. A step that clicks, types, and saves
  cannot be verified cleanly.
- Write evidence a machine can check: window title, OCR text,
  command output, file existence, button state.
- `tuning.retry` is 0 to 5. `tuning.timeout_seconds` is 1 to
  600. `tuning.preferred_detection` must be a detection path.
- Keep keywords specific. A keyword like `open` matches
  everything and selects the wrong playbook.

## Validation

```text
agentctl playbooks --validate my-playbook.yaml
```

Validation checks the schema, required fields, unique step
ids, known detection paths, tuning bounds, and refuses secret
fields. An invalid file in `custom-playbooks/` is listed as
invalid with its problems and is never used. Fix the file and
it loads on the next list, no restart of the format needed.

API, owner from this laptop only:

```text
GET  /playbooks/custom
POST /playbooks/custom/validate
POST /playbooks/custom/import
```

## Import

```text
agentctl playbooks --import my-playbook.yaml
agentctl playbooks --import my-playbook.yaml --overwrite
```

The file is validated before it is copied. The stored name
comes from `metadata.id`, for example `my-app.yaml`. Import
never overwrites without `--overwrite`.

## Permission Limits

A playbook is guidance, not permission. It cannot raise the
access level, change the permission type, approve its own
risky actions, or bypass owner approval. Strict, Balanced,
and Free still decide when Avelo asks first. Destructive
actions still need the owner. Write that into `notes` and
into step evidence, for example: confirm the VM name with the
owner before power off.

Never put a password, token, secret, API key, credential, or
OTP in a playbook. Validation refuses those fields. Secrets
belong in the owner password manager, never in a file the AI
reads as instructions.

## Success Evidence

`success_evidence` and each step `evidence` are the contract
for done. Avelo verifies before reporting success: screenshot
or region hash change, OCR text, UI tree state, or direct
command output. If evidence does not match, Avelo fails
honestly instead of guessing. Weak evidence, such as "it
looks fine", makes tuning useless. Strong evidence names the
exact text, title, file, or output that proves the result.

## Troubleshooting

| Problem | Fix |
|---|---|
| Playbook listed as invalid | Run `--validate`, fix each listed problem |
| Playbook never selected | Add the task words to `keywords` and `aliases` |
| Wrong playbook selected | Remove broad keywords, add specific ones |
| YAML parse error | Use spaces, not tabs. Quote text with a colon |
| Import says already exists | Use `--overwrite` only to replace on purpose |
| Step clicks the wrong element | Use exact element text, prefer `ui_tree`, then `ocr` |
| Task reports done too early | Strengthen `evidence` and `success_evidence` |
| Custom playbook lost after update | It is copied to the new folder. Check `custom-playbooks/` there |

YAML support covers mappings, lists, lists of mappings,
quoted strings, inline lists, comments, and block scalars.
Anchors and tags are refused. When in doubt, use JSON, which
is always exact.
