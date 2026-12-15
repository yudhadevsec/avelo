"""Inti revisi Avelo v1.9.6: ringkas, profil, Terms, tracker.

Modul ini sengaja tanpa dependensi baru. Semua fungsi murni
atau file lokal kecil, supaya RAM tetap ringan dan mudah dites.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WIB = timezone(timedelta(hours=7), "WIB")

# ---------------------------------------------------------------- Plan
PLANS = {"free": "Free Plan", "pro": "Pro Plan", "team": "Team Plan"}


def plan_label(tier) -> str:
    return PLANS.get(str(tier or "free").lower(), "Free Plan")


# ------------------------------------------------------- Tanggal lisensi
def format_license_date(value) -> str:
    """Satu format untuk semua tanggal lisensi: 13 Jan 2027, 09:43 WIB.

    Terima ISO UTC, ISO dengan offset, epoch detik, atau kosong.
    Nilai rusak dikembalikan apa adanya, tidak ditebak.
    """
    if value in (None, ""):
        return "-"
    moment = None
    if isinstance(value, (int, float)):
        try:
            moment = datetime.fromtimestamp(float(value), timezone.utc)
        except (OverflowError, OSError, ValueError):
            return str(value)
    else:
        text = str(value).strip()
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return text
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(WIB).strftime("%d %b %Y, %H:%M WIB")


# ------------------------------------------- Token + context optimization
_SECRET_RE = re.compile(
    r"(?i)(bearer\s+|(?:token|password|passwd|secret|api[_-]?key|"
    r"license[_-]?key)\s*[:=]\s*)[^\s,;]+")


def redact(text) -> str:
    return _SECRET_RE.sub(r"\1[redacted]", str(text or ""))


def estimate_tokens(value) -> int:
    """Perkiraan kasar token: sekitar 4 karakter per token."""
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    return max(1, (len(value) + 3) // 4)


def compact_value(value, max_chars=240, max_items=20, depth=0):
    """Ringkas nilai untuk context agent: potong, buang kosong.

    String panjang dipotong dengan penanda jumlah karakter asli.
    List dan dict dibatasi. None dan string kosong dibuang dari
    dict. Rahasia selalu teredaksi sebelum dipotong.
    """
    if isinstance(value, str):
        text = redact(value)
        if len(text) > max_chars:
            return text[:max_chars] + "…(+%d chars)" % (len(text) - max_chars)
        return text
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if item in (None, "", [], {}):
                continue
            if len(out) >= max_items:
                out["_truncated_keys"] = len(value) - max_items
                break
            out[str(key)] = compact_value(item, max_chars, max_items,
                                          depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        items = [compact_value(item, max_chars, max_items, depth + 1)
                 for item in value[:max_items]]
        if len(value) > max_items:
            items.append("…(+%d items)" % (len(value) - max_items))
        return items
    return value


def delta_value(before, after):
    """Hanya bagian yang berubah. Sama berarti dict kosong."""
    if before == after:
        return {}
    if isinstance(before, dict) and isinstance(after, dict):
        out = {}
        for key in sorted(set(before) | set(after), key=str):
            if key not in after:
                out[key] = None
            elif key not in before:
                out[key] = after[key]
            elif before[key] != after[key]:
                out[key] = delta_value(before[key], after[key])
        return out
    return after


def compact_response(data, max_tokens=800, before=None) -> dict:
    """Respons ringkas untuk agent dengan anggaran token.

    Bila `before` diberikan, hanya delta yang dikirim. Hasil
    membawa `_context` berisi perkiraan token sebelum dan
    sesudah, supaya agent bisa membuktikan hematnya.
    """
    payload = delta_value(before, data) if before is not None else data
    before_tokens = estimate_tokens(data)
    budget_chars = max(200, int(max_tokens) * 4)
    compact = compact_value(payload, max_chars=min(480, budget_chars // 2))
    text = json.dumps(compact, ensure_ascii=False, default=str)
    if len(text) > budget_chars and isinstance(compact, dict):
        # Turunkan bertahap: string lebih pendek, item lebih sedikit.
        for chars, items in ((160, 12), (80, 8), (40, 5)):
            compact = compact_value(payload, max_chars=chars,
                                    max_items=items)
            text = json.dumps(compact, ensure_ascii=False, default=str)
            if len(text) <= budget_chars:
                break
    result = dict(compact) if isinstance(compact, dict) else {"data": compact}
    result["_context"] = {
        "tokens_before": before_tokens,
        "tokens_after": estimate_tokens(text),
        "budget_tokens": int(max_tokens),
        "delta": before is not None,
    }
    return result


# ---------------------------------------------------------------- Profil
def user_config_dir() -> Path:
    """Folder config pengguna di luar folder instalasi.

    Profil dan lisensi tinggal di sini, jadi update ke folder
    baru tidak menghapus pilihan pengguna.
    """
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local) / "Avelo"
    override = os.environ.get("AVELO_CONFIG_DIR", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".avelo"


PROFILE_FILE_NAME = "profiles.json"
PROFILE_FIELDS = ("name", "role", "permission_type", "language",
                  "menu_mode", "popup", "popup_x", "popup_y",
                  "dashboard_columns", "dashboard_theme", "token_budget",
                  "security_mode", "team_lock_security_mode")
# Mode Keamanan terpisah dari Jenis Izin (permission_type).
# Ketat dan Seimbang untuk semua Plan. Bebas tanpa filter
# konten hanya Pro/Team, dipilih pemilik dengan konfirmasi.
SECURITY_MODES = ("strict", "balanced", "free")
PROFILE_DEFAULTS = {
    "name": "Default", "role": "operator",
    "permission_type": "balanced", "language": "id",
    "security_mode": "balanced", "team_lock_security_mode": False,
    "menu_mode": "easy", "popup": True, "popup_x": None, "popup_y": None,
    "dashboard_columns": ["name", "provider", "model", "status",
                          "task", "role", "plan"],
    "dashboard_theme": "dark", "token_budget": 800,
}


def profile_path(path=None) -> Path:
    return Path(path) if path else user_config_dir() / PROFILE_FILE_NAME


def load_profiles(path=None) -> dict:
    target = profile_path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    profiles = data.get("profiles") if isinstance(data, dict) else None
    if not isinstance(profiles, dict) or not profiles:
        profiles = {"Default": dict(PROFILE_DEFAULTS)}
    active = str(data.get("active") or "Default")
    if active not in profiles:
        active = next(iter(profiles))
    return {"active": active, "profiles": profiles}


def save_profiles(data, path=None) -> dict:
    target = profile_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    tmp.replace(target)
    return data


def clean_profile(raw) -> dict:
    profile = dict(PROFILE_DEFAULTS)
    for key in PROFILE_FIELDS:
        if isinstance(raw, dict) and raw.get(key) not in (None, ""):
            profile[key] = raw[key]
    profile["name"] = str(profile["name"]).strip()[:60] or "Default"
    if profile["role"] not in ("owner", "operator", "viewer", "auditor"):
        profile["role"] = "operator"
    if profile["permission_type"] not in ("strict", "balanced", "free"):
        profile["permission_type"] = "balanced"
    if profile["security_mode"] not in SECURITY_MODES:
        profile["security_mode"] = "balanced"
    profile["team_lock_security_mode"] = bool(
        profile["team_lock_security_mode"])
    profile["popup"] = bool(profile["popup"])
    # Migrasi popup kotak: posisi notch lama sengaja diabaikan.
    # Popup pertama selalu kecil di atas tengah; hanya posisi
    # popup hasil drag yang disimpan.
    profile.pop("notch_x", None)
    profile.pop("notch_y", None)
    for _axis in ("popup_x", "popup_y"):
        try:
            profile[_axis] = int(profile[_axis])
        except (TypeError, ValueError):
            profile[_axis] = None
    try:
        profile["token_budget"] = max(100, min(8000,
                                               int(profile["token_budget"])))
    except (TypeError, ValueError):
        profile["token_budget"] = 800
    cols = profile["dashboard_columns"]
    profile["dashboard_columns"] = [str(c)[:30] for c in cols][:8] \
        if isinstance(cols, list) else list(
            PROFILE_DEFAULTS["dashboard_columns"])
    return profile


def upsert_profile(raw, path=None, activate=True) -> dict:
    data = load_profiles(path)
    profile = clean_profile(raw)
    data["profiles"][profile["name"]] = profile
    if activate:
        data["active"] = profile["name"]
    save_profiles(data, path)
    return profile


def active_profile(path=None) -> dict:
    data = load_profiles(path)
    return clean_profile(data["profiles"].get(data["active"]))


def set_active_profile(name, path=None) -> dict:
    data = load_profiles(path)
    if name not in data["profiles"]:
        raise ValueError("profile_not_found")
    data["active"] = name
    save_profiles(data, path)
    return clean_profile(data["profiles"][name])


# ------------------------------------------------------------ Keamanan
def security_mode_label(mode, lang="id") -> str:
    labels = {
        "id": {"strict": "Ketat", "balanced": "Seimbang",
               "free": "Bebas"},
        "en": {"strict": "Strict", "balanced": "Balanced",
               "free": "Free"},
    }
    return labels.get(lang, labels["id"]).get(
        str(mode or "balanced").lower(), labels["id"]["balanced"])


def stored_security_mode(path=None) -> str:
    """Mode Keamanan tersimpan di profil aktif, tanpa cek tier."""
    return active_profile(path)["security_mode"]


def effective_security_mode(tier=None, path=None) -> dict:
    """Mode yang benar-benar berlaku untuk tier ini.

    Turun ke Free Plan saat mode Bebas: otomatis kembali
    Seimbang dan tersimpan, data dan pairing tidak dihapus.
    Tier kosong berarti tidak dicek, mode tersimpan dipakai.
    """
    profile = active_profile(path)
    mode = profile["security_mode"]
    tier_key = str(tier or "").lower()
    reset = False
    if mode == "free" and tier_key and tier_key not in ("pro", "team"):
        mode = "balanced"
        reset = True
        upsert_profile(dict(profile, security_mode=mode), path=path)
    return {"mode": mode, "tier": tier_key or None,
            "team_locked": bool(profile["team_lock_security_mode"]),
            "reset_to_balanced": reset}


def set_security_mode(mode, tier=None, confirmed=False, path=None) -> dict:
    """Ubah mode Keamanan profil aktif. Gagal dengan kode jelas.

    Bebas hanya Pro/Team dan butuh konfirmasi eksplisit pemilik.
    Kunci admin Team (team_lock_security_mode di profil) menolak
    perubahan mode anggota. Mode ini tidak menaikkan Level
    Akses atau Jenis Izin, dan tidak mematikan redaksi, audit
    log, atau emergency stop.
    """
    mode = str(mode or "").strip().lower()
    if mode not in SECURITY_MODES:
        raise ValueError("security_mode_invalid")
    profile = active_profile(path)
    if profile["team_lock_security_mode"] \
            and mode != profile["security_mode"]:
        raise ValueError("security_mode_team_locked")
    if mode == "free":
        if str(tier or "").lower() not in ("pro", "team"):
            raise ValueError("security_mode_pro_required")
        if not confirmed:
            raise ValueError("security_mode_confirmation_required")
    previous = profile["security_mode"]
    upsert_profile(dict(profile, security_mode=mode), path=path)
    return {"mode": mode, "previous": previous,
            "tier": str(tier or "").lower() or None,
            "team_locked": bool(profile["team_lock_security_mode"])}


# ----------------------------------------------------------------- Terms
TERMS = {
    "id": (
        "Syarat Penggunaan Avelo\n"
        "1. Avelo hanya untuk laptop milikmu atau yang pemiliknya "
        "memberi izin jelas.\n"
        "2. Full Access berjalan tanpa approval. Berikan hanya ke "
        "agent yang benar-benar kamu percaya.\n"
        "3. Always Allow melewati approval berikutnya. Cabut di "
        "Pengaturan Izin bila tidak lagi dibutuhkan.\n"
        "4. Lisensi Pro dan Team divalidasi server. Mengubah file "
        "lokal atau tanggal laptop tidak membuka fitur berbayar.\n"
        "5. Kamu bertanggung jawab atas aksi agent yang kamu beri "
        "akses. Emergency Stop dan Stop selalu tersedia.\n"
        "6. Jangan pakai Avelo untuk mengakses, mengubah, atau "
        "mengambil data tanpa hak.\n"
        "7. Avelo disediakan apa adanya sesuai lisensi Apache 2.0."),
    "en": (
        "Avelo Terms of Service\n"
        "1. Use Avelo only on your own laptop, or one whose owner "
        "gave clear permission.\n"
        "2. Full Access runs without approval. Give it only to an "
        "agent you fully trust.\n"
        "3. Always Allow skips later approvals. Revoke it in "
        "Permission Settings when no longer needed.\n"
        "4. Pro and Team licences are validated by the server. "
        "Editing local files or the laptop clock does not unlock "
        "paid features.\n"
        "5. You are responsible for actions by agents you grant "
        "access to. Emergency Stop and Stop are always available.\n"
        "6. Do not use Avelo to access, change, or take data "
        "without the right to do so.\n"
        "7. Avelo is provided as is under the Apache 2.0 licence."),
}


def terms_text(lang="id") -> str:
    return TERMS.get(lang, TERMS["id"])


# --------------------------------------------------------- Status agent
AGENT_STATES = ("connecting", "idle", "working", "waiting_approval",
                "done", "failed")


def normalize_agent_state(status):
    """Status lama dipetakan ke bahasa agent state 1.9.6."""
    text = str(status or "idle").strip().lower()
    if text in AGENT_STATES:
        return text
    return {"finished": "done", "complete": "done",
            "completed": "done", "connected": "idle",
            "running": "working", "queued": "idle",
            "waiting": "waiting_approval",
            "approval": "waiting_approval",
            "error": "failed"}.get(text, "working")


class AgentTracker:
    """Status agent yang sedang memakai Avelo: nama, provider, tugas.

    Di memori saja, ringan. Popup membaca snapshot ini.
    """

    def __init__(self, sink=None):
        self._lock = threading.Lock()
        self._agents = {}
        self._sink = Path(sink) if sink else None

    def update(self, name, provider="", model="", task="",
               status="working", now=None, activity=""):
        now = time.time() if now is None else now
        key = str(name or "agent")[:80]
        with self._lock:
            entry = self._agents.get(key, {"started_at": now})
            # Nilai kosong tidak menghapus provider/model/tugas lama,
            # supaya finish() dan heartbeat tidak mengosongkan status.
            agent_state = normalize_agent_state(status)
            if agent_state in ("done", "failed"):
                entry["finished_at"] = now
            elif agent_state == "working":
                entry.pop("finished_at", None)
            entry.update({
                "name": key,
                "provider": str(provider or entry.get("provider")
                                or "")[:60],
                "model": str(model or entry.get("model") or "")[:60],
                "task": (redact(task) if task
                         else entry.get("task") or "")[:160],
                "activity": (redact(activity) if activity
                             else entry.get("activity") or "")[:80],
                "activity_at": now if activity
                else entry.get("activity_at") or now,
                "status": str(status or "working")[:30],
                "agent_state": agent_state,
                "detail": (redact(activity) if activity
                           else entry.get("detail") or "")[:120],
                "last_seen_at": now,
            })
            self._agents[key] = entry
            rows = [dict(item) for item in self._agents.values()]
            result = dict(entry)
        self._write_sink(rows)
        return result

    def _write_sink(self, rows):
        if self._sink is None:
            return
        # Popup jalan di proses sendiri dan membaca file kecil
        # ini, jadi Tk tidak pernah hidup di thread agent.
        try:
            self._sink.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._sink.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows), encoding="utf-8")
            tmp.replace(self._sink)
        except OSError:
            pass

    def update_activity(self, name, activity, now=None, source="auto"):
        """Aktivitas real-time agent yang sedang bekerja.

        Hanya agent yang sudah claim dan masih working yang
        diperbarui, jadi aksi sesudah release tidak memunculkan
        popup lagi. Aktivitas sama yang beruntun tidak menulis
        file terus-menerus.
        """
        now = time.time() if now is None else now
        key = str(name or "")[:80]
        text = redact(activity)[:80]
        if not key or not text:
            return None
        with self._lock:
            entry = self._agents.get(key)
            if entry is None or str(entry.get("status") or "") \
                    in DONE_STATUSES:
                return None
            # Deskripsi heartbeat agent yang masih segar tidak
            # ditimpa label otomatis aksi berikutnya.
            if source != "agent" \
                    and entry.get("activity_source") == "agent" \
                    and now - float(entry.get("activity_at") or 0) < 5.0 \
                    and entry.get("activity") != text:
                return dict(entry)
            same = entry.get("activity") == text
            fresh = now - float(entry.get("activity_at") or 0) < 0.25
            entry["activity"] = text
            entry["detail"] = text[:120]
            entry["activity_source"] = source
            entry["activity_at"] = now
            entry["last_seen_at"] = now
            if str(entry.get("status") or "") not in DONE_STATUSES:
                entry["agent_state"] = "working"
            rows = [dict(item) for item in self._agents.values()]
            result = dict(entry)
        if not (same and fresh):
            self._write_sink(rows)
        return result

    def finish(self, name, status="done", now=None):
        return self.update(name, status=status, now=now)

    def snapshot(self, max_age=3600, now=None):
        now = time.time() if now is None else now
        with self._lock:
            rows = [dict(item) for item in self._agents.values()
                    if now - item.get("last_seen_at", 0) <= max_age]
        rows.sort(key=lambda item: item.get("last_seen_at", 0),
                  reverse=True)
        for row in rows:
            row["idle_seconds"] = round(now - row["last_seen_at"], 1)
            row["agent_state"] = normalize_agent_state(
                row.get("agent_state") or row.get("status"))
        return rows

    def agent_state(self, name="", now=None):
        """Satu status ringkas: state, detail, agent, tugas."""
        rows = self.snapshot(now=now)
        row = None
        if name:
            row = next((r for r in rows if r.get("name") == name),
                       None)
        if row is None and rows:
            row = rows[0]
        if row is None:
            return {"state": "idle", "detail": "", "agent": "",
                    "task": ""}
        return {"state": row["agent_state"],
                "detail": row.get("detail")
                or row.get("activity") or "",
                "agent": row.get("name") or "",
                "task": row.get("task") or ""}


TRACKER = AgentTracker(sink=user_config_dir() / "agent-status.json")
SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
DONE_STATUSES = ("done", "finished", "complete", "completed")

def asset_path(*parts):
    """Cari assets di layout sumber dan layout zip app/ + assets/."""
    for root in (BASE_DIR, BASE_DIR.parent):
        candidate = root.joinpath("assets", *parts)
        if candidate.exists():
            return candidate
    return BASE_DIR.joinpath("assets", *parts)


def popup_rows(rows, now=None, done_window=4.0):
    """Baris yang layak tampil di popup.

    Agent working selalu tampil. Agent done hanya tampil sesaat
    sesudah selesai (tanda selesai, lalu popup menutup sendiri),
    tidak menetap dan tidak muncul lagi dari status lama.
    """
    now = time.time() if now is None else now
    working = [r for r in rows
               if str(r.get("status") or "working") not in DONE_STATUSES]
    if working:
        return working[:3], False
    done = [r for r in rows
            if str(r.get("status") or "") in DONE_STATUSES
            and now - float(r.get("finished_at") or 0) <= done_window]
    return done[:3], bool(done)


def _truncate(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


ACTIVITY_LABELS = {
    "id": {
        "starting": "Memulai sesi", "working": "Bekerja",
        "screenshot": "Mengambil screenshot",
        "click": "Mengklik layar", "type": "Mengetik",
        "batch": "Menjalankan langkah GUI",
        "shell": "Menjalankan perintah",
        "open_app": "Membuka aplikasi",
        "read_screen": "Membaca layar",
        "find_text": "Mencari teks di layar",
        "wait": "Menunggu layar siap",
        "file": "Mengirim atau mengambil file",
        "browser": "Membaca browser",
        "verify": "Memeriksa hasil",
        "playbook": "Memakai playbook",
        "job": "Menjalankan job",
        "approval": "Menunggu izin",
        "done": "Selesai",
    },
    "en": {
        "starting": "Starting session", "working": "Working",
        "screenshot": "Taking a screenshot",
        "click": "Clicking the screen", "type": "Typing",
        "batch": "Running GUI steps",
        "shell": "Running a command",
        "open_app": "Opening an app",
        "read_screen": "Reading the screen",
        "find_text": "Finding text on screen",
        "wait": "Waiting for the screen",
        "file": "Moving a file",
        "browser": "Reading the browser",
        "verify": "Checking the result",
        "playbook": "Using a playbook",
        "job": "Running a job",
        "approval": "Waiting for approval",
        "done": "Done",
    },
}

# Aksi audit -> keterangan singkat popup. Aksi yang tidak ada di
# sini tidak mengubah keterangan, supaya popup tidak berisik.
_ACTIVITY_BY_ACTION = (
    (("session.claim",), "starting"),
    (("screenshot", "screen.hash"), "screenshot"),
    (("mouse", "ui.click", "ui.invoke", "detect.click",
      "live.mouse", "state.act"), "click"),
    (("keyboard", "ui.set_value", "live.keyboard"), "type"),
    (("actions.batch", "live.batch"), "batch"),
    (("shell",), "shell"),
    (("apps.launch",), "open_app"),
    (("ui.tree", "ui.find", "ui.marks", "detect.find", "state.read"), "read_screen"),
    (("ui.find_text", "ui.click_text"), "find_text"),
    (("ui.wait", "screen.wait_change", "state.wait"), "wait"),
    (("files.",), "file"),
    (("browser.",), "browser"),
    (("verify.",), "verify"),
    (("playbook.",), "playbook"),
    (("jobs.",), "job"),
    (("permission.approval_required", "task.approval.request"),
     "approval"),
)


def activity_for_action(action) -> str:
    """Kode aktivitas popup dari nama aksi audit, atau kosong."""
    text = str(action or "")
    for prefixes, code in _ACTIVITY_BY_ACTION:
        if any(text == item or text.startswith(item)
               for item in prefixes):
            return code
    return ""


def activity_label(activity, lang="id") -> str:
    """Keterangan singkat popup, EN/ID.

    Kode dikenal diterjemahkan. Teks bebas dari agent dipakai
    apa adanya sesudah redaksi dan pemotongan.
    """
    text = str(activity or "").strip()
    labels = ACTIVITY_LABELS.get(lang, ACTIVITY_LABELS["id"])
    if text in labels:
        return labels[text]
    return _truncate(redact(text), 42)


_SECURITY_MODE_CACHE = {"mtime": None, "mode": "balanced"}


def stored_security_mode_cached(path=None) -> str:
    """Mode tersimpan dengan cache mtime, untuk tick popup."""
    target = profile_path(path)
    try:
        mtime = target.stat().st_mtime
    except OSError:
        return "balanced"
    if _SECURITY_MODE_CACHE["mtime"] != mtime:
        _SECURITY_MODE_CACHE["mtime"] = mtime
        _SECURITY_MODE_CACHE["mode"] = stored_security_mode(path)
    return _SECURITY_MODE_CACHE["mode"]


def popup_display_rows(rows, lang="id", now=None, security_mode=None):
    """Baris popup kotak: logo Avelo, nama agent, aktivitas.

    Logo agent dinamis menyusul di versi 2.0. Untuk sekarang
    logo Avelo saja, kecil, di kiri. Keterangan adalah
    aktivitas real-time; tugas sesi jadi cadangan bila belum
    ada aktivitas.
    """
    shown, is_done = popup_rows(rows, now=now)
    out = []
    for row in shown[:2]:
        who = row.get("name") or "agent"
        if row.get("provider"):
            who += " \u00b7 " + row["provider"]
        if is_done:
            detail = "\u2713 " + activity_label("done", lang)
        else:
            detail = activity_label(row.get("activity"), lang) \
                or _truncate(row.get("task") or "", 42) \
                or activity_label("working", lang)
            # Indikator mode Bebas tetap kecil di popup yang sama.
            if str(security_mode or "").lower() == "free":
                detail = _truncate(
                    "%s \u00b7 %s" % (
                        detail, security_mode_label("free", lang)), 42)
        out.append({
            "logo": "avelo",
            "name": _truncate(who, 28),
            "detail": _truncate(detail, 42),
            "done": is_done,
        })
    return out


def loading_squares(frame=0, done=False, count=10):
    """Kotak loading: terisi satu-satu, lalu ulang. Jelas."""
    if done:
        return tuple(True for _ in range(count))
    filled = int(frame) % (count + 1)
    return tuple(index < filled for index in range(count))


def popup_lines(rows, frame=0, lang="id"):
    """Baris popup kecil. Kosong berarti tidak ada yang ditampilkan."""
    shown = popup_display_rows(rows, lang=lang)
    if not shown:
        return []
    lines = []
    for row in shown:
        squares = "".join("\u25a0" if on else "\u25a1"
                          for on in loading_squares(frame, row["done"]))
        mark = "\u2713 " if row["done"] else ""
        lines.append("%s%s \u2014 %s %s" % (
            mark, row["name"], row["detail"], squares))
    return lines


POPUP_WIDTH = 288          # popup kecil, bukan notch lebar
POPUP_MIN_WIDTH = 248
POPUP_MAX_WIDTH = 320
POPUP_ROW_H = 62
POPUP_TOP = 10             # kecil di atas tengah layar
POPUP_SHADOW = 4


def popup_content_width(rows, measure=None):
    """Lebar popup mengikuti isi, tetap kecil 248-320 px."""
    widest = 0
    for row in rows or []:
        if measure is not None:
            text_w = max(measure(row.get("name") or "", True),
                         measure(row.get("detail") or "", False))
        else:
            text_w = max(len(row.get("name") or "") * 7,
                         len(row.get("detail") or "") * 6)
        widest = max(widest, int(text_w))
    # padding 14 + logo 34 + jarak 10 + teks + padding 14
    width = 14 + 34 + 10 + widest + 14
    return max(POPUP_MIN_WIDTH, min(POPUP_MAX_WIDTH, width))


def popup_default_position(screen_width, width=POPUP_WIDTH):
    """Popup kecil di atas tengah layar."""
    return (max(0, (int(screen_width) - int(width)) // 2), POPUP_TOP)


def popup_snap(x, y, screen_width, width=POPUP_WIDTH):
    """Dekat tepi atas: rapat; dekat tengah: pas tengah."""
    home_x, home_y = popup_default_position(screen_width, width)
    if y <= 36:
        y = home_y
        if abs(x - home_x) <= 80:
            x = home_x
    return int(x), int(y)


def popup_mask_region(profile=None, screen_width=None):
    """Daerah popup sendiri untuk dimask dari frame diff.

    Animasi loading boxes popup bukan perubahan layar pengguna.
    Posisi mengikuti profil hasil drag; tanpa posisi tersimpan,
    fallback atas tengah. Popup mati berarti tidak ada mask.
    """
    profile = clean_profile(profile) if profile else active_profile()
    if not profile.get("popup", True):
        return None
    x, y = profile.get("popup_x"), profile.get("popup_y")
    if x is None or y is None:
        x, y = popup_default_position(screen_width or 1920)
    margin = 8
    return {"x": max(0, int(x) - margin),
            "y": max(0, int(y) - margin),
            "w": POPUP_MAX_WIDTH + margin * 2,
            "h": POPUP_ROW_H + POPUP_SHADOW + margin * 2}


def avelo_popup_logo_path():
    """Logo Avelo kecil untuk popup. Logo agent menyusul 2.0."""
    for name in ("avelo-popup.png", "avelo-icon.png"):
        path = asset_path(name)
        if path.exists():
            return path
    return None


class _FileTracker:
    """Baca status agent dari file sink untuk proses popup."""

    def __init__(self, path=None):
        self.path = Path(path) if path else \
            user_config_dir() / "agent-status.json"

    def snapshot(self, max_age=3600, now=None):
        now = time.time() if now is None else now
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [row for row in rows if isinstance(row, dict)
                and now - float(row.get("last_seen_at") or 0) <= max_age]


class TrackerPopup:
    """Popup status agent kecil di atas tengah layar.

    Kotak kecil, bukan notch: logo Avelo di kiri, nama agent
    dan keterangan aktivitas real-time singkat, deretan kotak
    loading yang terisi satu-satu di bawahnya. Muncul turun
    sambil memudar, selesai tampil centang dan kotak hijau
    sesaat lalu menutup sendiri. Bisa digeser, dekat tepi
    atas menempel lagi di tengah, posisi disimpan ke profil.
    Bisa dimatikan dari profil; mati berarti tidak muncul
    sama sekali. Tanpa tkinter/layar popup diam saja dan
    Avelo tetap jalan. Animasi ringan: gambar ulang hanya
    saat isi atau kotak loading berubah.
    """

    WIDTH = POPUP_WIDTH
    ROW_H = POPUP_ROW_H
    ENTER_MS = 180
    LEAVE_MS = 160
    DONE_HOLD_MS = 1100
    TICK_MS = 110        # kotak loading + cek status real-time
    ANIM_TICK_MS = 45    # hanya selama muncul/menutup

    def __init__(self, tracker=None, enabled=True, lang="id",
                 position=None, on_position=None):
        self.tracker = tracker or TRACKER
        self.enabled = bool(enabled)
        self.lang = lang
        self.position = position  # (x, y) atau None = atas tengah
        self.on_position = on_position
        self._thread = None
        self._process = None
        self._stop = threading.Event()

    def start(self):
        if not self.enabled or self._thread or self._process:
            return False
        if os.environ.get("AVELO_POPUP_INPROCESS") == "1":
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return True
        # Proses sendiri: Tk bersih saat agent berhenti, popup
        # tidak bisa menjatuhkan agent.
        try:
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NO_WINDOW", 0)
            self._process = subprocess.Popen(
                [sys.executable, str(BASE_DIR / "avelo_core.py"),
                 "--popup", self.lang],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                **kwargs)
            return True
        except OSError:
            return False

    def stop(self):
        self._stop.set()
        if self._process is not None:
            try:
                self._process.terminate()
            except OSError:
                pass
            self._process = None

    def _run(self):
        try:
            import tkinter
        except Exception:
            return
        try:
            self._popup(tkinter)
        except Exception:
            return

    def _popup(self, tkinter):
        key, bg = "#010203", "#10131d"
        fg, muted = "#f5f7fb", "#9aa3b8"
        root = tkinter.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=key)
        for attr, value in (("-transparentcolor", key), ("-alpha", 0.0)):
            try:
                root.attributes(attr, value)
            except Exception:
                pass
        root.withdraw()
        canvas = tkinter.Canvas(root, width=POPUP_WIDTH,
                                height=self.ROW_H + POPUP_SHADOW,
                                bg=key, highlightthickness=0, bd=0,
                                cursor="fleur")
        canvas.pack()
        images = {}  # PhotoImage harus tetap dirujuk
        try:
            from tkinter import font as tkfont
            name_font = tkfont.Font(family="Segoe UI", size=10,
                                    weight="bold")
            detail_font = tkfont.Font(family="Segoe UI", size=9)
        except Exception:
            name_font = detail_font = None

        state = {"mode": "hidden", "since": 0.0, "signature": None,
                 "x": None, "y": None, "drag": None, "rows": [],
                 "width": POPUP_WIDTH,
                 "height": self.ROW_H + POPUP_SHADOW, "frame": 0}

        def measure(text, bold):
            font = name_font if bold else detail_font
            if font is not None:
                try:
                    return font.measure(text)
                except Exception:
                    pass
            return len(text) * (7 if bold else 6)

        def fit_text(text, bold, max_width):
            text = str(text or "")
            if measure(text, bold) <= max_width:
                return text
            while text and measure(text + "\u2026", bold) > max_width:
                text = text[:-1]
            return text.rstrip() + "\u2026"

        def clamp(x, y, width=None):
            width = state["width"] if width is None else width
            return (max(0, min(int(x),
                               root.winfo_screenwidth() - width)),
                    max(0, min(int(y), root.winfo_screenheight()
                               - state["height"])))

        def place(x, y, width=None):
            if width is not None:
                state["width"] = int(width)
            state["x"], state["y"] = clamp(x, y)
            root.geometry("%dx%d+%d+%d" % (state["width"],
                                           state["height"],
                                           state["x"], state["y"]))
            canvas.configure(width=state["width"],
                             height=state["height"])

        def default_place(width=None):
            width = state["width"] if width is None else width
            if self.position and self.position[0] is not None \
                    and self.position[1] is not None:
                place(self.position[0], self.position[1], width)
            else:
                place(*popup_default_position(root.winfo_screenwidth(),
                                              width), width)

        def load_logo(size=34):
            path = avelo_popup_logo_path()
            if path is None:
                return None
            cache_key = (str(path), size)
            if cache_key in images:
                return images[cache_key]
            try:
                photo = tkinter.PhotoImage(file=str(path))
                step = max(1, round(photo.width() / size))
                if step > 1:
                    photo = photo.subsample(step, step)
                images[cache_key] = photo
                return photo
            except Exception:
                return None

        def box_points(x0, y0, x1, y1, radius):
            r = min(radius, (y1 - y0) / 2, (x1 - x0) / 2)
            points = []
            corners = ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180))
            for cx, cy, start in corners:
                for i in range(9):
                    a = math.radians(start + i * 11.25)
                    points += [cx + r * math.cos(a),
                               cy + r * math.sin(a)]
            return points

        def draw(rows, frame=0):
            state["rows"] = rows
            width = popup_content_width(rows, measure)
            box_h = self.ROW_H * max(1, len(rows))
            state["height"] = box_h + POPUP_SHADOW
            canvas.configure(width=width, height=state["height"])
            canvas.delete("all")
            # Bayangan satu lapis saja, ringan.
            canvas.create_polygon(
                box_points(2, 3, width - 1, box_h + 3, 10),
                fill="#070a12", outline="")
            canvas.create_polygon(
                box_points(0, 0, width - 3, box_h, 10),
                fill=bg, outline="#2a3042", width=1)
            photo = load_logo()
            text_x = 58
            text_w = width - text_x - 14
            for index, row in enumerate(rows):
                top = self.ROW_H * index
                if index:
                    canvas.create_line(14, top, width - 17, top,
                                       fill="#232838")
                if photo is not None:
                    canvas.create_image(31, top + 27, image=photo)
                else:
                    canvas.create_oval(14, top + 10, 48, top + 44,
                                       fill="#38bdf8", outline="")
                    canvas.create_text(31, top + 27, text="A",
                                       fill="#10131d",
                                       font=("Segoe UI", 13, "bold"))
                canvas.create_text(
                    text_x, top + 17, anchor="w",
                    text=fit_text(row["name"], True, text_w), fill=fg,
                    font=("Segoe UI", 10, "bold"))
                canvas.create_text(
                    text_x, top + 34, anchor="w",
                    text=fit_text(row["detail"], False, text_w),
                    fill="#4ade80" if row["done"] else muted,
                    font=("Segoe UI", 9))
                # Kotak loading jelas: terisi satu-satu.
                squares = loading_squares(frame, row["done"])
                for i, on in enumerate(squares):
                    sx = text_x + i * 11
                    canvas.create_rectangle(
                        sx, top + 46, sx + 7, top + 53,
                        fill=("#4ade80" if row["done"]
                              else "#38bdf8") if on else "#2a3042",
                        outline="")
            canvas.tag_bind("all", "<ButtonPress-1>", press)
            canvas.tag_bind("all", "<B1-Motion>", motion)
            canvas.tag_bind("all", "<ButtonRelease-1>", release)
            if state["x"] is None:
                default_place(width)
            elif state["drag"]:
                place(state["x"], state["y"], width)
            else:
                # Lebar berubah: jaga titik tengah popup tetap.
                center = state["x"] + state["width"] // 2
                place(center - width // 2, state["y"], width)

        def press(event):
            if state["x"] is None:
                return
            state["drag"] = (event.x_root - state["x"],
                             event.y_root - state["y"])
            if state["mode"] == "entering":
                state["mode"] = "visible"
            try:
                canvas.grab_set()
            except Exception:
                pass

        def motion(event):
            if state["drag"]:
                place(event.x_root - state["drag"][0],
                      event.y_root - state["drag"][1])
                root.update_idletasks()

        def release(_event):
            if state["drag"]:
                x, y = popup_snap(state["x"], state["y"],
                                  root.winfo_screenwidth(),
                                  state["width"])
                place(x, y)
                if self.on_position:
                    try:
                        self.on_position(state["x"], state["y"])
                    except Exception:
                        pass
            state["drag"] = None
            try:
                canvas.grab_release()
            except Exception:
                pass

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", motion)
        canvas.bind("<ButtonRelease-1>", release)
        root.bind("<ButtonPress-1>", press)
        root.bind("<B1-Motion>", motion)
        root.bind("<ButtonRelease-1>", release)

        def set_alpha(value):
            try:
                root.attributes("-alpha", max(0.0, min(1.0, value)))
            except Exception:
                pass

        def tick():
            if self._stop.is_set():
                images.clear()
                root.destroy()
                return
            now = time.monotonic()
            if state["drag"]:
                root.after(30, tick)
                return
            rows = popup_display_rows(
                self.tracker.snapshot(), lang=self.lang,
                security_mode=stored_security_mode_cached())
            is_done = bool(rows) and rows[0]["done"]
            signature = tuple((r["name"], r["detail"], r["done"])
                              for r in rows)
            mode = state["mode"]
            if rows and not is_done:
                if mode in ("hidden", "leaving", "done"):
                    state.update(mode="entering", since=now,
                                 signature=signature, frame=0)
                    draw(rows, frame=0)
                    root.deiconify()
                    root.lift()
                elif signature != state["signature"]:
                    # Aktivitas berubah: keterangan ikut berubah
                    # saat itu juga, kotak loading jalan terus.
                    state["signature"] = signature
                    draw(rows, frame=state["frame"])
            elif rows and is_done:
                if mode in ("visible", "entering"):
                    draw(rows)
                    state.update(mode="done", since=now,
                                 signature=signature)
            elif mode in ("visible", "entering"):
                state.update(mode="leaving", since=now)
            mode = state["mode"]
            delay = self.TICK_MS
            if mode == "entering":
                delay = self.ANIM_TICK_MS
                progress = min(1.0, (now - state["since"]) * 1000
                               / self.ENTER_MS)
                ease = 1 - (1 - progress) ** 3
                set_alpha(ease)
                if state["y"] is not None:
                    root.geometry("+%d+%d" % (
                        state["x"],
                        state["y"] - int(12 * (1 - ease))))
                if progress >= 1.0:
                    state["mode"] = "visible"
                    set_alpha(1.0)
                    place(state["x"], state["y"])
            elif mode == "visible":
                set_alpha(1.0)
                state["frame"] += 1
                if rows:
                    draw(rows, frame=state["frame"])
            elif mode == "done":
                set_alpha(1.0)
                if (now - state["since"]) * 1000 >= self.DONE_HOLD_MS:
                    state.update(mode="leaving", since=now)
            elif mode == "leaving":
                delay = self.ANIM_TICK_MS
                progress = min(1.0, (now - state["since"]) * 1000
                               / self.LEAVE_MS)
                ease = progress ** 3
                set_alpha(1.0 - ease)
                if state["y"] is not None:
                    root.geometry("+%d+%d" % (
                        state["x"], state["y"] - int(10 * ease)))
                if progress >= 1.0:
                    root.withdraw()
                    set_alpha(0.0)
                    state.update(mode="hidden", signature=None)
                    if state["y"] is not None:
                        place(state["x"], state["y"])
            root.after(delay, tick)

        tick()
        root.mainloop()

# ------------------------------------------------------------------ RAM
def process_rss_mb() -> float:
    """RAM proses ini dalam MB. 0 bila tidak bisa diukur."""
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux: KB, macOS: byte.
        return round(rss / 1024.0 if rss < 10_000_000 else rss / 1048576.0, 1)
    except Exception:
        pass
    try:  # Windows: struct PROCESS_MEMORY_COUNTERS harus lengkap.
        # Struct kepotong membuat cb terlalu kecil dan panggilan
        # gagal, Doctor lalu menulis RAM: - di Windows asli.
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = kernel32.GetCurrentProcess()
        get_info = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if get_info is None:
            get_info = ctypes.windll.psapi.GetProcessMemoryInfo
        get_info.argtypes = [wintypes.HANDLE,
                             ctypes.POINTER(_Counters), wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        if get_info(handle, ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / 1048576.0, 1)
    except Exception:
        pass
    return 0.0


# ------------------------------------------------------------------ Log
def format_log_line(level, event, agent="", result="ok", detail="",
                    now=None) -> str:
    """Satu baris .log rapi: waktu level event agent hasil detail."""
    moment = datetime.fromtimestamp(
        time.time() if now is None else now, timezone.utc)
    parts = [moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
             str(level or "INFO").upper().ljust(5),
             "event=%s" % (event or "-"),
             "agent=%s" % (str(agent or "-").replace(" ", "_")),
             "result=%s" % (result or "ok")]
    clean = redact(detail).replace("\n", " ")[:300]
    if clean:
        parts.append("detail=%s" % clean)
    return " ".join(parts)


def append_log(path, level, event, agent="", result="ok", detail="",
               max_bytes=2_000_000):
    """Tulis .log dengan rotasi sederhana satu berkas cadangan."""
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.stat().st_size > max_bytes:
            target.replace(target.with_suffix(".log.1"))
        with target.open("a", encoding="utf-8") as handle:
            handle.write(format_log_line(level, event, agent, result,
                                         detail) + "\n")
        return True
    except OSError:
        return False


# ------------------------------------------------------------- Integritas
def integrity_manifest(root=None, names=None) -> dict:
    """SHA256 berkas inti. Deteksi perubahan, bukan anti tamper mutlak."""
    root = Path(root or BASE_DIR)
    names = names or ("agent.py", "menu.py", "agentctl.py",
                      "license_client.py", "avelo_core.py",
                      "update_checker.py", "dashboard.py", "safety.py")
    out = {}
    for name in names:
        path = root / name
        if path.exists():
            out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def verify_integrity(manifest, root=None) -> dict:
    current = integrity_manifest(root, list((manifest or {}).keys()))
    changed = [name for name, digest in (manifest or {}).items()
               if current.get(name) != digest]
    return {"ok": not changed, "changed": changed,
            "checked": len(manifest or {})}


def _popup_main(argv=None):
    """Proses popup: baca status file, posisi dari profil lokal."""
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = argv[1] if len(argv) > 1 else "id"
    profile = active_profile()
    if not profile.get("popup", True):
        return 0
    position = (profile.get("popup_x"), profile.get("popup_y"))

    def save_position(x, y):
        upsert_profile(dict(active_profile(),
                            popup_x=int(x), popup_y=int(y)))

    popup = TrackerPopup(tracker=_FileTracker(), enabled=True, lang=lang,
                         position=position if None not in position
                         else None,
                         on_position=save_position)
    popup._run()
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--popup":
        raise SystemExit(_popup_main())
