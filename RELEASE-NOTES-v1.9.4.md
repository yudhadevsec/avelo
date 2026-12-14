# Avelo v1.9.4

License client for the freemium tiers.

- Free works without a key: remote basic, pairing basic, core
  playbook.
- Pro and Team activate through the license server, bound to one
  laptop. Tester trial is Pro for 30 days.
- Signed token verified locally. Bad signature, expired token,
  unknown tier, and another laptop token are refused.
- License menu in Easy and Advanced Mode, English and Indonesia.
  Status tier, remaining time, bound laptop, enter key, unbind.
- Menu clean and clear: names only, every item has a
  explanation in a new Help menu, grouped in two aligned
  columns with space between groups. Account Free, Pro bright
  purple, Team bright orange, owner greeting when the server
  sends a name. Label ★ PRO disappears once active.
  Loading bar, pairing yellow waiting and green success with
  replace or cancel [y/N], error next steps, and Start.bat
  opens the menu by itself after a 2.5 second splash.
- Validation online at start and periodically. Offline Pro works
  until the offline date, then returns to Free.
- Revoked or expired keys return to Free with a short reason.
  Data and pairing are not deleted.
- Key and token stay in the user config folder, outside the
  install folder, so zip updates do not overwrite them.
- Update check and custom playbook lists are Pro in the API and
  CLI too, not only in the menu. Free lists hide custom
  playbooks.
- Keyboard text keeps colons and capital letters. The main menu
  repeats the last result above the prompt. The dashboard reuses
  its open tab when it can.
- Licence key entry formats itself: paste or type with or
  without strips, spaces, lower or upper case. Grouped stars
  and a `(17/17)` count show, strips appear automatically, and
  a wrong length is refused locally with a clear message.
