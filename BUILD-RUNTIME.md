# Build Runtime

The release package contains a `runtime/` folder.
It holds Python 3.12.8 for Windows x86-64 and the dependencies
from `requirements.txt`.
Users do not need to install Python.

The `runtime/` folder is not stored in Git.
It is large and contains binaries.

## How to Build

1. Take the official Python 3.12.8 MSI files from python.org:
   `core`, `exe`, `lib`, and `tcltk`.
2. Extract the MSI files into one `runtime/` folder.
3. Put the dependency wheels in `runtime/Lib/site-packages`.
4. Place `runtime/` next to `Start.bat`.
5. Build the package with `python scripts/build_release.py`.
   It refuses token, config, state, log, and cache files, and it
   includes only `Playbook/catalog.json` and `Playbook/README.md`
   from the playbook folders. Playbook content is downloaded on
   demand per task, so the core package stays light.
6. The release package is named
   `Avelo-v<version>.zip`, for example `Avelo-v1.9.3.zip`.

## Package Contents

The zip contains the menu, agent, MCP adapter, client helper,
assets, and documents: `README.md`, `README.id.md`, `API.md`,
`CHANGELOG.md`, `SECURITY.md`, `BUILD-RUNTIME.md`,
the release notes, and `LICENSE`.

## Package Check

Before release, make sure:

- `runtime/python.exe` and `runtime/pythonw.exe` exist
- The dependencies in `requirements.txt` can be imported
- `Start.bat` opens the menu
- Start gives `RUNNING` status and `Admin: Yes`
- Guide shows Ready to set when every check passes
- The language choice switches between English and Indonesia
- Pairing shows the code and countdown timer in a clear table
- Stop and Exit really stop the agent, and the folder can be deleted
- The zip contains no token, config, pairing data, state, PID,
  permission file, language file, menu mode file, log, update
  cache, playbook cache, candidate, or navigation map
- The zip contains `Playbook/catalog.json` but no playbook
  folder content

Never put `runtime/`, `dist/`, a token, config, pairing data, state,
a PID file, or a log into Git.
