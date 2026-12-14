"""RBAC dan mode izin Avelo.

Role menentukan kemampuan token client. Mode izin menentukan apakah
aksi kuning dan merah perlu persetujuan pemilik laptop.

Setting permanen disimpan lokal di permissions.json:
mode dan daftar always allow forever. Always allow biasa hanya
hidup selama proses agent berjalan.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROLES = {"owner", "operator", "viewer", "auditor"}
MODES = {"strict", "balanced", "free"}
DEFAULT_MODE = "balanced"
DECISIONS = {"allow_once", "always_allow", "always_allow_forever", "deny"}

# Scope maksimum tiap role. Scope token tidak boleh melewati ini.
ROLE_MAX_SCOPES = {
    "owner": {"read", "file", "shell", "gui", "admin"},
    "operator": {"read", "file", "shell", "gui", "admin"},
    "viewer": {"read"},
    "auditor": {"read"},
}
# Scope bawaan bila pairing menentukan role tanpa scope eksplisit.
ROLE_DEFAULT_SCOPES = {
    "owner": ["admin", "file", "gui", "read", "shell"],
    "operator": ["admin", "file", "gui", "read", "shell"],
    "viewer": ["read"],
    "auditor": ["read"],
}
# Kemampuan endpoint per role. Scope tetap dicek terpisah.
ROLE_CAPABILITIES = {
    "owner": {"status", "screenshot", "inventory", "audit", "task_read",
              "task_write", "gui", "shell", "file", "admin",
              "settings_read", "tokens"},
    "operator": {"status", "screenshot", "inventory", "task_read",
                 "task_write", "gui", "shell", "file", "admin"},
    "viewer": {"status", "screenshot"},
    "auditor": {"status", "audit", "task_read"},
}


def now_iso(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(
        time.time() if ts is None else ts, timezone.utc).isoformat()


def normalize_role(role, default: str = "operator") -> str:
    """Role kosong berarti token lama: operator, agar tidak putus."""
    if role is None or str(role).strip() == "":
        return default
    value = str(role).strip().lower()
    if value not in ROLES:
        raise ValueError("Role tidak dikenal: %s" % value)
    return value


def normalize_mode(mode) -> str:
    if mode is None or str(mode).strip() == "":
        return DEFAULT_MODE
    value = str(mode).strip().lower()
    if value not in MODES:
        raise ValueError("Mode izin tidak dikenal: %s" % value)
    return value


def normalize_decision(decision, approved: Optional[bool] = None) -> str:
    """Keputusan baru, dengan kompatibilitas approved true/false lama."""
    if decision is None or str(decision).strip() == "":
        if approved is None:
            raise ValueError("decision wajib diisi")
        return "allow_once" if approved else "deny"
    value = str(decision).strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "allow": "allow_once",
        "once": "allow_once",
        "always": "always_allow",
        "forever": "always_allow_forever",
        "reject": "deny",
        "denied": "deny",
    }
    value = aliases.get(value, value)
    if value not in DECISIONS:
        raise ValueError("Keputusan tidak dikenal: %s" % value)
    return value


def role_can(role, capability: str) -> bool:
    try:
        role = normalize_role(role)
    except ValueError:
        return False
    return capability in ROLE_CAPABILITIES.get(role, set())


def scopes_for_role(role, scopes=None) -> list[str]:
    """Scope akhir token: bawaan role, atau eksplisit di dalam batas role."""
    role = normalize_role(role)
    if scopes is None:
        return list(ROLE_DEFAULT_SCOPES[role])
    if isinstance(scopes, str):
        scopes = [item.strip() for item in re.split(r"[;,]", scopes)]
    result = sorted({str(item).strip().lower()
                     for item in scopes if str(item).strip()})
    unknown = [item for item in result
               if item not in {"read", "file", "shell", "gui", "admin"}]
    if unknown:
        raise ValueError("Scope tidak dikenal: %s" % ", ".join(unknown))
    over = [item for item in result if item not in ROLE_MAX_SCOPES[role]]
    if over:
        raise ValueError(
            "Role %s tidak boleh scope %s" % (role, ", ".join(over)))
    return result


def action_type(action) -> str:
    """Jenis aksi untuk always allow. Stabil dan tidak berisi isi perintah."""
    if isinstance(action, dict):
        kind = str(action.get("type") or action.get("action") or "").strip().lower()
        if kind:
            return re.sub(r"[^a-z0-9_.-]+", "-", kind)[:80]
        text = str(action.get("command") or action.get("detail") or "")
    else:
        text = str(action or "")
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(words[:3])[:80] or "action"


class PermissionStore:
    """Mode izin dan always allow. Forever di disk, session di memori."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self._session_grants: set[tuple[str, str]] = set()
        self._once_grants: list[tuple[str, str]] = []

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("mode", DEFAULT_MODE)
                data.setdefault("always_allow_forever", [])
                return data
        except (OSError, ValueError):
            pass
        return {"mode": DEFAULT_MODE, "always_allow_forever": []}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        if os.name != "nt":
            try:
                tmp.chmod(0o600)
            except OSError:
                pass
        tmp.replace(self.path)

    def mode(self) -> str:
        with self.lock:
            try:
                return normalize_mode(self._read().get("mode"))
            except ValueError:
                return DEFAULT_MODE

    def set_mode(self, mode: str) -> dict:
        value = normalize_mode(mode)
        with self.lock:
            data = self._read()
            data["mode"] = value
            self._write(data)
        return self.settings()

    def forever_grants(self) -> list[dict]:
        with self.lock:
            grants = self._read().get("always_allow_forever") or []
        return [dict(item) for item in grants if isinstance(item, dict)]

    def session_grants(self) -> list[dict]:
        with self.lock:
            return [{"role": role, "action_type": kind}
                    for role, kind in sorted(self._session_grants)]

    def settings(self) -> dict:
        return {
            "mode": self.mode(),
            "modes": sorted(MODES),
            "roles": sorted(ROLES),
            "always_allow": self.session_grants(),
            "always_allow_forever": self.forever_grants(),
        }

    def grant_once(self, role: str, kind: str) -> dict:
        role = normalize_role(role)
        kind = action_type(kind)
        with self.lock:
            self._once_grants.append((role, kind))
        return {"role": role, "action_type": kind, "scope": "once"}

    def consume_once(self, role: str, kind: str) -> bool:
        role = normalize_role(role)
        kind = action_type(kind)
        with self.lock:
            if (role, kind) in self._once_grants:
                self._once_grants.remove((role, kind))
                return True
        return False

    def grant_session(self, role: str, kind: str) -> dict:
        role = normalize_role(role)
        kind = action_type(kind)
        with self.lock:
            self._session_grants.add((role, kind))
        return {"role": role, "action_type": kind, "scope": "session"}

    def grant_forever(self, role: str, kind: str, granted_by: str = "Owner") -> dict:
        role = normalize_role(role)
        kind = action_type(kind)
        with self.lock:
            data = self._read()
            grants = [item for item in (data.get("always_allow_forever") or [])
                      if isinstance(item, dict)]
            for item in grants:
                if item.get("role") == role and item.get("action_type") == kind:
                    return {**item, "scope": "forever"}
            grant = {"role": role, "action_type": kind,
                     "granted_by": str(granted_by or "Owner")[:80],
                     "granted_at": now_iso()}
            grants.append(grant)
            data["always_allow_forever"] = grants
            self._write(data)
        return {**grant, "scope": "forever"}

    def revoke_forever(self, role: str = "", kind: str = "") -> dict:
        """Cabut satu grant forever, atau semua bila role/kind kosong."""
        with self.lock:
            data = self._read()
            grants = [item for item in (data.get("always_allow_forever") or [])
                      if isinstance(item, dict)]
            if role or kind:
                role = normalize_role(role) if role else ""
                kind = action_type(kind) if kind else ""
                kept = [item for item in grants
                        if not ((not role or item.get("role") == role)
                                and (not kind or item.get("action_type") == kind))]
            else:
                kept = []
            removed = len(grants) - len(kept)
            data["always_allow_forever"] = kept
            self._write(data)
        return {"ok": True, "removed": removed,
                "always_allow_forever": kept}

    def clear_session_grants(self) -> dict:
        with self.lock:
            removed = len(self._session_grants)
            self._session_grants.clear()
        return {"ok": True, "removed": removed}

    def is_always_allowed(self, role: str, kind: str) -> Optional[dict]:
        role = normalize_role(role)
        kind = action_type(kind)
        with self.lock:
            if (role, kind) in self._session_grants:
                return {"role": role, "action_type": kind, "scope": "session"}
        for item in self.forever_grants():
            if item.get("role") == role and item.get("action_type") == kind:
                return {**item, "scope": "forever"}
        return None

    def evaluate(self, level: str, role: str, kind: str) -> dict:
        """Keputusan mode untuk satu aksi.

        Hasil: allow, approval, atau blocked, plus alasan dan grant.
        Strict tidak memakai always allow sama sekali.
        Full Access (owner) jalan tanpa approval di semua mode.
        Peringatan risikonya tampil saat pairing Full Access
        dipilih, dan di Help serta License.
        """
        mode = self.mode()
        level = str(level or "green").strip().lower()
        if normalize_role(role) == "owner":
            return {"decision": "allow", "mode": mode, "level": level,
                    "reason": "Full Access: tanpa approval.",
                    "grant": None}
        if level == "green":
            return {"decision": "allow", "mode": mode, "level": level,
                    "reason": "Aksi hijau bebas di semua mode.", "grant": None}
        with self.lock:
            if (normalize_role(role), action_type(kind)) in self._once_grants:
                return {"decision": "allow", "mode": mode, "level": level,
                        "reason": "Allow once dari pemilik.",
                        "grant": {"role": normalize_role(role),
                                  "action_type": action_type(kind),
                                  "scope": "once"}}
        if level == "red":
            if mode == "strict":
                return {"decision": "approval", "mode": mode, "level": level,
                        "reason": "Mode strict: aksi merah perlu persetujuan pemilik.",
                        "grant": None}
            return {"decision": "blocked", "mode": mode, "level": level,
                    "reason": "Aksi merah diblokir di mode %s." % mode,
                    "grant": None}
        # Kuning.
        if mode == "free":
            return {"decision": "allow", "mode": mode, "level": level,
                    "reason": "Mode free: aksi kuning dalam scope bebas.",
                    "grant": None}
        if mode == "balanced":
            grant = self.is_always_allowed(role, kind)
            if grant:
                return {"decision": "allow", "mode": mode, "level": level,
                        "reason": "Always allow untuk role dan jenis aksi ini.",
                        "grant": grant}
        return {"decision": "approval", "mode": mode, "level": level,
                "reason": "Mode %s: aksi kuning perlu persetujuan pemilik." % mode,
                "grant": None}
