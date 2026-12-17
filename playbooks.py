"""Playbook Avelo on-demand dari repo GitHub atau mirror.

Playbook lengkap tinggal di repo, folder Playbook per aplikasi,
misalnya Playbook/01-VMware/playbook.json. Paket inti Avelo
ringan: hanya membawa snapshot catalog.json kecil. Saat tugas
datang, Avelo memilih playbook dari katalog berdasarkan kata
kunci tugas, mengunduh hanya playbook itu, memverifikasi hash
SHA256 dari katalog, lalu menyimpannya di cache lokal
playbooks-cache. Tugas berikutnya memakai cache.

Bila offline dan playbook belum ada di cache, fungsi ini gagal
jujur. Langkah tidak pernah ditebak.

Token baca repo private sama dengan cek update:
AVELO_GITHUB_TOKEN atau config update lokal di luar paket.
Mirror bisa dipasang lewat AVELO_PLAYBOOK_BASE_URL.

Belajar otomatis tetap terpisah. Keberhasilan terverifikasi
masuk file kandidat, pemilik menyetujui sebelum permanen.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = Path(__file__).resolve().parent
BUNDLED_CATALOG = Path(os.environ.get(
    "AVELO_PLAYBOOK_CATALOG", BASE_DIR / "Playbook" / "catalog.json"))
CACHE_DIR = Path(os.environ.get(
    "AVELO_PLAYBOOK_CACHE", BASE_DIR / "playbooks-cache"))
CANDIDATES_FILE = Path(os.environ.get(
    "AVELO_PLAYBOOK_CANDIDATES", BASE_DIR / "playbook-candidates.json"))
LEARNED_FILE = Path(os.environ.get(
    "AVELO_LEARNED_PLAYBOOKS", BASE_DIR / "learned-playbooks.json"))
CATALOG_TTL_SECONDS = 24 * 60 * 60

REQUIRED_FIELDS = ("id", "name", "steps", "success_evidence")
STEP_FIELDS = ("id", "action", "element", "detection", "evidence")


class PlaybookError(RuntimeError):
    pass


class PlaybookOffline(PlaybookError):
    pass


class PlaybookHashMismatch(PlaybookError):
    pass


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")


def validate_playbook(playbook: dict) -> list[str]:
    """Daftar masalah. Kosong berarti playbook layak dipakai."""
    problems = []
    if not isinstance(playbook, dict):
        return ["playbook bukan objek"]
    for field in REQUIRED_FIELDS:
        if not playbook.get(field):
            problems.append("field %s kosong" % field)
    steps = playbook.get("steps")
    if not isinstance(steps, list) or not steps:
        problems.append("steps kosong")
    else:
        for index, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                problems.append("step %d bukan objek" % index)
                continue
            for field in STEP_FIELDS:
                if not str(step.get(field) or "").strip():
                    problems.append("step %d field %s kosong" % (index, field))
    if not playbook.get("detection_order"):
        problems.append("detection_order kosong")
    return problems


def validate_catalog(catalog: dict) -> list[str]:
    problems = []
    entries = catalog.get("playbooks") if isinstance(catalog, dict) else None
    if not isinstance(entries, list) or not entries:
        return ["katalog kosong"]
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("entri katalog bukan objek")
            continue
        for field in ("id", "name", "version", "app", "folder",
                      "path", "sha256", "size", "keywords"):
            if not entry.get(field):
                problems.append("entri %s field %s kosong"
                                % (entry.get("id") or "?", field))
        if entry.get("sha256") and not re.fullmatch(
                r"[0-9a-f]{64}", str(entry["sha256"])):
            problems.append("entri %s hash tidak valid" % entry.get("id"))
        path = str(entry.get("path") or "")
        if path.startswith("/") or ".." in path.split("/"):
            problems.append("entri %s path tidak aman" % entry.get("id"))
    return problems


# --- Sumber unduhan: mirror atau GitHub API repo private ---

def _mirror_base() -> str:
    return os.environ.get("AVELO_PLAYBOOK_BASE_URL", "").strip().rstrip("/")


def _fetch_bytes(relative_path: str,
                 fetcher: Optional[Callable] = None,
                 timeout: int = 20) -> bytes:
    """Ambil satu file Playbook dari mirror atau repo.

    relative_path contoh Playbook/catalog.json atau
    Playbook/01-VMware/playbook.json.
    """
    if fetcher is not None:
        return fetcher(relative_path)
    mirror = _mirror_base()
    if mirror:
        # Mirror menunjuk folder Playbook, jadi awalan dibuang.
        suffix = relative_path
        if suffix.startswith("Playbook/"):
            suffix = suffix[len("Playbook/"):]
        request = urllib.request.Request(
            mirror + "/" + suffix,
            headers={"User-Agent": "Avelo-Playbooks"})
    else:
        import update_checker
        settings = update_checker.github_settings()
        branch = os.environ.get("AVELO_PLAYBOOK_BRANCH", "main").strip() or "main"
        url = ("https://api.github.com/repos/%s/contents/%s?ref=%s"
               % (settings["repo"], relative_path, branch))
        headers = {
            "Accept": "application/vnd.github.raw+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Avelo-Playbooks",
        }
        if settings["token"]:
            headers["Authorization"] = "Bearer " + settings["token"]
        request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _offline_message(what: str) -> str:
    return ("Playbook %s belum ada di cache lokal dan tidak bisa "
            "diunduh sekarang. Periksa jaringan dan token baca "
            "repo, lalu coba lagi. Langkah tidak ditebak." % what)


# --- Katalog ---

def load_catalog(cache_dir: Optional[Path] = None,
                 bundled_path: Optional[Path] = None,
                 fetcher: Optional[Callable] = None,
                 allow_network: bool = True,
                 force_refresh: bool = False,
                 now: Optional[float] = None) -> dict:
    """Katalog playbook. Refresh dari repo maksimal sehari sekali.

    Urutan: cache segar, unduhan repo, cache lama, snapshot
    bawaan paket. Pemilihan tugas tetap jalan saat offline.
    """
    cache_dir = Path(cache_dir or CACHE_DIR)
    cached_file = cache_dir / "catalog.json"
    meta_file = cache_dir / "catalog-meta.json"
    now = time.time() if now is None else now
    cached = _read_json(cached_file)
    meta = _read_json(meta_file)
    fresh = (cached and not validate_catalog(cached)
             and now - float(meta.get("fetched_at") or 0)
             < CATALOG_TTL_SECONDS)
    if fresh and not force_refresh:
        return {**cached, "source": "cache"}
    if allow_network:
        try:
            raw = _fetch_bytes("Playbook/catalog.json", fetcher)
            catalog = json.loads(raw.decode("utf-8"))
            if validate_catalog(catalog):
                raise PlaybookError("Katalog dari repo tidak valid.")
            cache_dir.mkdir(parents=True, exist_ok=True)
            cached_file.write_bytes(raw)
            _write_json(meta_file, {"fetched_at": now})
            return {**catalog, "source": "download"}
        except Exception:
            pass
    if cached and not validate_catalog(cached):
        return {**cached, "source": "cache-stale"}
    bundled = _read_json(bundled_path or BUNDLED_CATALOG)
    if bundled and not validate_catalog(bundled):
        return {**bundled, "source": "bundled"}
    raise PlaybookOffline(_offline_message("catalog"))


def catalog_entries(catalog: Optional[dict] = None, **kwargs) -> list[dict]:
    catalog = catalog or load_catalog(**kwargs)
    return [entry for entry in catalog.get("playbooks") or []
            if isinstance(entry, dict)]


def _cache_file(entry: dict, cache_dir: Path) -> Path:
    return cache_dir / ("%s-%s.json" % (_slug(entry.get("id")),
                                        _slug(entry.get("version"))))


def is_cached(entry: dict, cache_dir: Optional[Path] = None) -> bool:
    path = _cache_file(entry, Path(cache_dir or CACHE_DIR))
    if not path.exists():
        return False
    raw = path.read_bytes()
    return (len(raw) == int(entry.get("size") or -1)
            and hashlib.sha256(raw).hexdigest() == entry.get("sha256"))


def list_playbooks(catalog: Optional[dict] = None,
                   cache_dir: Optional[Path] = None,
                   custom_dir: Optional[Path] = None,
                   include_custom: bool = True,
                   include_team: bool = False,
                   team_dir: Optional[Path] = None,
                   **kwargs) -> list[dict]:
    """Custom lokal dulu, lalu playbook tim, lalu katalog inti.

    Tidak mengunduh playbook apa pun. Bila katalog diberikan
    eksplisit, daftar hanya dari katalog itu. Playbook tim
    hanya tampil bila include_team, yaitu tier Team aktif.
    """
    result = []
    custom_ids = set()
    if include_custom and catalog is None:
        for entry in list_custom_playbooks(custom_dir):
            result.append(entry)
            custom_ids.add(_slug(entry.get("id")))
    if include_team and catalog is None:
        for entry in list_team_playbooks(team_dir):
            if _slug(entry.get("id")) in custom_ids:
                continue
            result.append(entry)
            custom_ids.add(_slug(entry.get("id")))
    for entry in catalog_entries(catalog, **kwargs):
        if _slug(entry.get("id")) in custom_ids:
            continue
        item = dict(entry)
        item["cached"] = is_cached(entry, cache_dir)
        item["source"] = "cache" if item["cached"] else "catalog"
        item.setdefault("valid", True)
        result.append(item)
    return result


def playbook_summary(entry: dict) -> dict:
    return {
        "id": entry.get("id"), "name": entry.get("name"),
        "version": entry.get("version"), "app": entry.get("app"),
        "folder": entry.get("folder"), "size": entry.get("size"),
        "sha256": entry.get("sha256"),
        "keywords": entry.get("keywords") or [],
        "cached": bool(entry.get("cached")),
        "source": entry.get("source") or "catalog",
        "valid": entry.get("valid", True),
        "problems": entry.get("problems") or [],
    }


# --- Pemilihan dari tugas ---

def _score_entry(entry: dict, task_text: str) -> int:
    task = " " + re.sub(r"\s+", " ", str(task_text or "").lower()) + " "
    score = 0
    names = [entry.get("id"), entry.get("name"), entry.get("app")]
    names += list(entry.get("aliases") or [])
    for name in names:
        text = str(name or "").strip().lower()
        if text and text in task:
            score += 50 + len(text)
    for keyword in entry.get("keywords") or []:
        text = str(keyword or "").strip().lower()
        if not text:
            continue
        if " " in text:
            if text in task:
                score += 30 + len(text)
        elif re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(text),
                       task):
            score += 20 + len(text)
    return score


def select_playbooks(task_text: str, catalog: Optional[dict] = None,
                     custom_dir: Optional[Path] = None,
                     include_custom: bool = True,
                     include_team: bool = False,
                     team_dir: Optional[Path] = None,
                     **kwargs) -> list[dict]:
    """Playbook yang cocok untuk tugas, skor tertinggi dulu.

    Custom lokal pengguna menang atas playbook tim dan inti
    dengan id sama, karena tuning pengguna memang untuk
    mengalahkannya. Playbook tim menang atas katalog inti.
    """
    scored = []
    custom_ids = set()
    if include_custom and catalog is None:
        for entry in list_custom_playbooks(custom_dir):
            if not entry.get("valid"):
                continue
            custom_ids.add(_slug(entry.get("id")))
            score = _score_entry(entry, task_text)
            if score > 0:
                item = dict(entry)
                item["score"] = score + 1000
                scored.append(item)
    if include_team and catalog is None:
        for entry in list_team_playbooks(team_dir):
            if not entry.get("valid"):
                continue
            if _slug(entry.get("id")) in custom_ids:
                continue
            custom_ids.add(_slug(entry.get("id")))
            score = _score_entry(entry, task_text)
            if score > 0:
                item = dict(entry)
                item["score"] = score + 500
                scored.append(item)
    for entry in catalog_entries(catalog, **kwargs):
        if _slug(entry.get("id")) in custom_ids:
            continue
        score = _score_entry(entry, task_text)
        if score > 0:
            item = dict(entry)
            item["score"] = score
            scored.append(item)
    scored.sort(key=lambda item: (-item["score"], item.get("folder") or ""))
    return scored


def select_playbook(task_text: str, catalog: Optional[dict] = None,
                    **kwargs) -> Optional[dict]:
    ranked = select_playbooks(task_text, catalog, **kwargs)
    return ranked[0] if ranked else None


def find_catalog_entry(query: str, catalog: Optional[dict] = None,
                       **kwargs) -> Optional[dict]:
    wanted = _slug(query)
    for entry in catalog_entries(catalog, **kwargs):
        names = [entry.get("id"), entry.get("name"), entry.get("app"),
                 entry.get("folder")] + list(entry.get("aliases") or [])
        if wanted in {_slug(name) for name in names}:
            return entry
    return select_playbook(query, catalog, **kwargs)


# --- Unduh per kebutuhan, cache, verifikasi hash ---

def _parse_verified(raw: bytes, entry: dict) -> dict:
    if len(raw) != int(entry.get("size") or -1) \
            or hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
        raise PlaybookHashMismatch(
            "Playbook %s ditolak. Hash SHA256 atau ukuran tidak "
            "cocok dengan katalog." % entry.get("id"))
    book = json.loads(raw.decode("utf-8"))
    problems = validate_playbook(book)
    if problems:
        raise PlaybookError(
            "Playbook %s tidak valid: %s"
            % (entry.get("id"), "; ".join(problems)))
    return book


def ensure_playbook(query: str, catalog: Optional[dict] = None,
                    cache_dir: Optional[Path] = None,
                    fetcher: Optional[Callable] = None,
                    allow_network: bool = True,
                    include_custom: bool = True,
                    include_team: bool = False, **kwargs) -> dict:
    """Pastikan satu playbook tersedia, unduh bila belum cache.

    query boleh id, nama aplikasi, atau teks tugas. Hanya
    playbook yang dibutuhkan yang diunduh.
    """
    cache_dir = Path(cache_dir or CACHE_DIR)
    if include_custom and catalog is None:
        custom = _custom_entry_for(query, kwargs.get("custom_dir"))
        if custom is not None:
            book = custom["playbook"]
            return {"ok": True, "playbook": book, "entry": custom,
                    "source": "custom",
                    "version": custom.get("version"),
                    "sha256": custom.get("sha256"),
                    "cache_path": custom.get("path")}
    if include_team and catalog is None:
        team = _team_entry_for(query, kwargs.get("team_dir"))
        if team is not None:
            book = team["playbook"]
            return {"ok": True, "playbook": book, "entry": team,
                    "source": "team",
                    "version": team.get("version"),
                    "sha256": team.get("sha256"),
                    "cache_path": team.get("path")}
    catalog = catalog or load_catalog(
        cache_dir=cache_dir, fetcher=fetcher,
        allow_network=allow_network, **kwargs)
    entry = find_catalog_entry(query, catalog)
    if entry is None:
        raise PlaybookError(
            "Tidak ada playbook yang cocok untuk tugas ini: %s"
            % str(query)[:200])
    cache_file = _cache_file(entry, cache_dir)
    if cache_file.exists():
        try:
            book = _parse_verified(cache_file.read_bytes(), entry)
            return {"ok": True, "playbook": book, "entry": entry,
                    "source": "cache", "version": entry.get("version"),
                    "sha256": entry.get("sha256"),
                    "cache_path": str(cache_file)}
        except (PlaybookHashMismatch, PlaybookError, ValueError):
            # Cache rusak tidak dipakai. Coba unduh ulang di bawah.
            try:
                cache_file.unlink(missing_ok=True)
            except OSError:
                pass
    if not allow_network:
        raise PlaybookOffline(_offline_message(entry.get("id")))
    try:
        raw = _fetch_bytes(str(entry.get("path") or ""), fetcher)
    except PlaybookError:
        raise
    except Exception as exc:
        raise PlaybookOffline(_offline_message(entry.get("id"))) from exc
    book = _parse_verified(raw, entry)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".json.tmp")
    tmp.write_bytes(raw)
    tmp.replace(cache_file)
    return {"ok": True, "playbook": book, "entry": entry,
            "source": "download", "version": entry.get("version"),
            "sha256": entry.get("sha256"),
            "cache_path": str(cache_file)}


def ensure_playbook_for_task(task_text: str, **kwargs) -> dict:
    return ensure_playbook(task_text, **kwargs)


def load_learned_playbooks(path: Optional[Path] = None) -> list[dict]:
    data = _read_json(path or LEARNED_FILE)
    books = data.get("playbooks") if isinstance(data.get("playbooks"), list) else []
    return [book for book in books if isinstance(book, dict)
            and not validate_playbook(book)]


class PlaybookStore:
    """Kandidat belajar otomatis. Pemilik yang memutuskan."""

    def __init__(self, candidates_path: Optional[Path] = None,
                 learned_path: Optional[Path] = None):
        self.candidates_path = candidates_path or CANDIDATES_FILE
        self.learned_path = learned_path or LEARNED_FILE

    def _candidates(self) -> list[dict]:
        data = _read_json(self.candidates_path)
        items = data.get("candidates")
        return items if isinstance(items, list) else []

    def _save_candidates(self, items: list[dict]) -> None:
        _write_json(self.candidates_path, {"candidates": items})

    def propose(self, playbook: dict, evidence: str,
                verified: bool = False, source: str = "") -> dict:
        """Simpan kandidat dari keberhasilan terverifikasi saja."""
        if not verified:
            raise ValueError(
                "Kandidat ditolak. Hanya keberhasilan terverifikasi "
                "yang boleh jadi kandidat playbook.")
        if not str(evidence or "").strip():
            raise ValueError("Kandidat ditolak. Bukti berhasil wajib ada.")
        problems = validate_playbook(playbook)
        if problems:
            raise ValueError("Playbook tidak valid: " + "; ".join(problems))
        candidate = {
            "id": "candidate-" + secrets.token_hex(6),
            "status": "pending",
            "playbook": playbook,
            "evidence": str(evidence)[:2000],
            "source": str(source or "")[:200],
            "created_at": time.time(),
            "decided_at": None,
            "decided_by": "",
        }
        items = self._candidates()
        items.append(candidate)
        self._save_candidates(items)
        return candidate

    def list_candidates(self, status: str = "") -> list[dict]:
        items = self._candidates()
        if status:
            items = [item for item in items if item.get("status") == status]
        return items

    def _decide(self, candidate_id: str, approve: bool,
                owner_approved: bool, decided_by: str = "Owner") -> dict:
        if not owner_approved:
            raise PermissionError(
                "Keputusan kandidat butuh persetujuan pemilik.")
        items = self._candidates()
        for item in items:
            if item.get("id") != candidate_id:
                continue
            if item.get("status") != "pending":
                raise ValueError("Kandidat sudah diputuskan.")
            item["status"] = "approved" if approve else "rejected"
            item["decided_at"] = time.time()
            item["decided_by"] = decided_by
            if approve:
                learned = load_learned_playbooks(self.learned_path)
                book = dict(item["playbook"])
                learned = [old for old in learned
                           if _slug(old.get("id")) != _slug(book.get("id"))]
                learned.append(book)
                _write_json(self.learned_path, {"playbooks": learned})
            self._save_candidates(items)
            return item
        raise LookupError("Kandidat tidak ditemukan.")

    def approve(self, candidate_id: str, owner_approved: bool = False,
                decided_by: str = "Owner") -> dict:
        return self._decide(candidate_id, True, owner_approved, decided_by)

    def reject(self, candidate_id: str, owner_approved: bool = False,
               decided_by: str = "Owner") -> dict:
        return self._decide(candidate_id, False, owner_approved, decided_by)

# --- Custom playbook pengguna, format IaC JSON/YAML ---

CUSTOM_DIR = Path(os.environ.get(
    "AVELO_CUSTOM_PLAYBOOKS", BASE_DIR / "custom-playbooks"))
PLAYBOOK_API_VERSION = "avelo.dev/v1"
DETECTION_PATHS = ("direct", "cdp", "ui_tree", "ocr",
                   "region_screenshot", "screenshot")
CUSTOM_EXTENSIONS = (".json", ".yaml", ".yml")


def detection_layers_for_playbook(book: dict,
                                  proven_path: str = "") -> list[str]:
    """Urutan deteksi playbook, fast lane hanya jalur terbukti.

    Fast lane melewati OCR dan CDP hanya bila tuning.fast_lane
    true dan proven_path adalah direct atau ui_tree yang sudah
    berhasil pada langkah yang sama. Screenshot tetap manual.
    """
    order = [str(item) for item in book.get("detection_order") or []
             if str(item) in DETECTION_PATHS]
    tuning = book.get("tuning") or {}
    if tuning.get("fast_lane") is True and proven_path in (
            "direct", "ui_tree"):
        return [proven_path]
    return order
_SECRET_KEYS = {"password", "token", "secret", "api_key", "apikey",
                "otp", "credential", "credentials"}


def custom_playbook_dir(path: Optional[Path] = None) -> Path:
    return Path(path or os.environ.get("AVELO_CUSTOM_PLAYBOOKS")
                or CUSTOM_DIR)


def _yaml_scalar(text: str):
    text = text.strip()
    if text == "" or text in ("~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if (text.startswith('"') and text.endswith('"')) or \
            (text.startswith("'") and text.endswith("'")):
        try:
            return json.loads(text) if text[0] == '"' else \
                text[1:-1].replace("''", "'")
        except ValueError:
            return text[1:-1]
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_yaml_scalar(part) for part in _split_inline(inner)]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        result = {}
        if inner:
            for part in _split_inline(inner):
                key, _, value = part.partition(":")
                result[key.strip().strip("\"'")] = _yaml_scalar(value)
        return result
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _split_inline(text: str) -> list[str]:
    parts, depth, quote, current = [], 0, "", ""
    for char in text:
        if quote:
            current += char
            if char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += char
    if current.strip():
        parts.append(current.strip())
    return parts


def _strip_yaml_comment(line: str) -> str:
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index].rstrip()
    return line.rstrip()


def parse_yaml_subset(text: str):
    """Parser YAML aman untuk subset playbook IaC.

    Mendukung mapping, list, list of mapping, scalar, string
    dikutip, inline list/map, komentar, dan block scalar | dan >.
    Anchor, tag, dan konstruksi YAML lain ditolak jujur.
    Bila PyYAML tersedia, parser resmi itu yang dipakai.
    """
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text)
    except ImportError:
        pass
    lines = []
    for number, raw in enumerate(str(text).splitlines(), 1):
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            raise PlaybookError(
                "YAML baris %d memakai tab. Pakai spasi." % number)
        stripped = _strip_yaml_comment(raw)
        if not stripped.strip() or stripped.strip() in ("---", "..."):
            continue
        if re.search(r"(^|\s)[&*!][A-Za-z0-9_-]+", stripped):
            raise PlaybookError(
                "YAML baris %d memakai anchor atau tag yang tidak "
                "didukung." % number)
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip(), number])
    if not lines:
        return {}

    def parse_block(index, indent):
        if index >= len(lines):
            return None, index
        if lines[index][1].startswith("- ") or lines[index][1] == "-":
            return parse_list(index, indent)
        return parse_map(index, indent)

    def parse_list(index, indent):
        result = []
        while index < len(lines) and lines[index][0] == indent and \
                (lines[index][1].startswith("- ")
                 or lines[index][1] == "-"):
            content = lines[index][1][1:].strip()
            if not content:
                value, index = parse_block(index + 1, lines[index + 1][0]) \
                    if index + 1 < len(lines) else (None, index + 1)
                result.append(value)
                continue
            if re.match(r"^[^:\[\]{},]+:\s", content) or \
                    content.endswith(":"):
                # List of mapping: baris pertama seolah indent+2.
                virtual = indent + 2
                lines[index] = [virtual, content, lines[index][2]]
                value, index = parse_map(index, virtual)
                result.append(value)
                continue
            result.append(_yaml_scalar(content))
            index += 1
        return result, index

    def parse_map(index, indent):
        result = {}
        while index < len(lines) and lines[index][0] == indent and \
                not lines[index][1].startswith("- "):
            content = lines[index][1]
            match = re.match(r"^([^:]+):(?:\s+(.*))?$", content)
            if not match:
                raise PlaybookError(
                    "YAML baris %d tidak valid: %s"
                    % (lines[index][2], content))
            key = match.group(1).strip().strip("\"'")
            value_text = (match.group(2) or "").strip()
            index += 1
            if value_text in ("|", ">", "|-", ">-"):
                block = []
                while index < len(lines) and lines[index][0] > indent:
                    block.append(lines[index][1])
                    index += 1
                result[key] = (" " if value_text.startswith(">")
                               else "\n").join(block)
            elif value_text:
                result[key] = _yaml_scalar(value_text)
            elif index < len(lines) and lines[index][0] > indent:
                value, index = parse_block(index, lines[index][0])
                result[key] = value
            elif index < len(lines) and lines[index][0] == indent and \
                    lines[index][1].startswith("- "):
                value, index = parse_list(index, indent)
                result[key] = value
            else:
                result[key] = None
        return result, index

    value, index = parse_block(0, lines[0][0])
    if index != len(lines):
        raise PlaybookError(
            "YAML baris %d indentasinya tidak konsisten."
            % lines[index][2])
    return value


def parse_playbook_text(text: str, fmt: str = "") -> dict:
    """Parse JSON atau YAML menjadi dict, belum dinormalisasi."""
    fmt = str(fmt or "").strip().lower().lstrip(".")
    stripped = str(text or "").strip()
    if fmt in ("yaml", "yml") or (not fmt and not stripped.startswith("{")):
        data = parse_yaml_subset(text)
    else:
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise PlaybookError("JSON playbook tidak valid: %s" % exc)
    if not isinstance(data, dict):
        raise PlaybookError("Playbook harus berupa objek mapping.")
    return data


def normalize_playbook(data: dict) -> dict:
    """Format IaC apiVersion/kind/metadata/spec menjadi flat.

    Format flat lama tetap diterima apa adanya.
    """
    if not isinstance(data, dict):
        return {}
    if "metadata" not in data and "spec" not in data:
        return dict(data)
    metadata = data.get("metadata") or {}
    spec = data.get("spec") or {}
    if not isinstance(metadata, dict) or not isinstance(spec, dict):
        return dict(data)
    book = dict(spec)
    for field in ("id", "name", "version", "app", "description",
                  "author"):
        if metadata.get(field) is not None:
            book[field] = metadata[field]
    book.setdefault("version", "1.0.0")
    book["apiVersion"] = data.get("apiVersion") or PLAYBOOK_API_VERSION
    book["kind"] = data.get("kind") or "Playbook"
    return book


def _find_secret_keys(value, path="") -> list[str]:
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            here = "%s.%s" % (path, key) if path else str(key)
            if str(key).strip().lower() in _SECRET_KEYS:
                found.append(here)
            found.extend(_find_secret_keys(item, here))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_find_secret_keys(item, "%s[%d]" % (path, index)))
    return found


def validate_playbook_schema(data: dict) -> list[str]:
    """Skema custom playbook. Kosong berarti valid.

    Lebih ketat dari validate_playbook: identitas, versi, jalur
    deteksi, tuning, dan larangan menyimpan rahasia diperiksa.
    """
    problems = []
    if not isinstance(data, dict):
        return ["playbook bukan objek"]
    if "metadata" in data or "spec" in data or "apiVersion" in data \
            or "kind" in data:
        if data.get("apiVersion") != PLAYBOOK_API_VERSION:
            problems.append(
                "apiVersion harus %s" % PLAYBOOK_API_VERSION)
        if data.get("kind") != "Playbook":
            problems.append("kind harus Playbook")
        if not isinstance(data.get("metadata"), dict):
            problems.append("metadata harus objek")
        if not isinstance(data.get("spec"), dict):
            problems.append("spec harus objek")
    book = normalize_playbook(data)
    problems.extend(validate_playbook(book))
    if book.get("id") and not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*", str(book["id"])):
        problems.append("id harus huruf kecil, angka, dan tanda hubung")
    version = str(book.get("version") or "")
    if version and not re.fullmatch(r"\d+\.\d+\.\d+", version):
        problems.append("version harus format x.y.z")
    for field in ("aliases", "keywords", "window_titles",
                  "success_evidence"):
        value = book.get(field)
        if value is not None and (not isinstance(value, list)
                                  or not all(isinstance(v, str)
                                             for v in value)):
            problems.append("%s harus daftar teks" % field)
    order = book.get("detection_order")
    if isinstance(order, list):
        for path in order:
            if path not in DETECTION_PATHS:
                problems.append("detection_order tidak dikenal: %s" % path)
    steps = book.get("steps") if isinstance(book.get("steps"), list) else []
    seen_ids = set()
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        step_id = str(step.get("id") or "")
        if step_id in seen_ids:
            problems.append("step id duplikat: %s" % step_id)
        seen_ids.add(step_id)
        if step.get("detection") and \
                step["detection"] not in DETECTION_PATHS:
            problems.append(
                "step %d detection tidak dikenal: %s"
                % (index, step["detection"]))
    tuning = book.get("tuning")
    if tuning is not None:
        if not isinstance(tuning, dict):
            problems.append("tuning harus objek")
        else:
            retry = tuning.get("retry")
            if retry is not None and (not isinstance(retry, int)
                                      or not 0 <= retry <= 5):
                problems.append("tuning.retry harus bilangan 0 sampai 5")
            timeout = tuning.get("timeout_seconds")
            if timeout is not None and (
                    not isinstance(timeout, (int, float))
                    or not 1 <= timeout <= 600):
                problems.append(
                    "tuning.timeout_seconds harus 1 sampai 600")
            preferred = tuning.get("preferred_detection")
            if preferred is not None and preferred not in DETECTION_PATHS:
                problems.append(
                    "tuning.preferred_detection tidak dikenal: %s"
                    % preferred)
            fast_lane = tuning.get("fast_lane")
            if fast_lane is not None and not isinstance(fast_lane, bool):
                problems.append("tuning.fast_lane harus boolean")
    for secret in _find_secret_keys(data):
        problems.append(
            "field rahasia tidak boleh di playbook: %s" % secret)
    # Hilangkan duplikat, urutan tetap.
    return list(dict.fromkeys(problems))


def load_playbook_file(path) -> dict:
    """Baca satu file JSON/YAML, normalisasi, validasi skema."""
    path = Path(path)
    if path.suffix.lower() not in CUSTOM_EXTENSIONS:
        raise PlaybookError(
            "Format playbook harus .json, .yaml, atau .yml: %s"
            % path.name)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PlaybookError("Playbook tidak bisa dibaca: %s" % exc)
    data = parse_playbook_text(
        raw.decode("utf-8"), path.suffix.lower().lstrip("."))
    problems = validate_playbook_schema(data)
    if problems:
        raise PlaybookError(
            "Playbook %s tidak valid: %s"
            % (path.name, "; ".join(problems)))
    book = normalize_playbook(data)
    book.setdefault("version", "1.0.0")
    book["source"] = "custom"
    book["custom_path"] = str(path)
    book["sha256"] = hashlib.sha256(raw).hexdigest()
    book["size"] = len(raw)
    return book


def validate_playbook_file(path) -> dict:
    """Hasil validasi tanpa melempar, untuk CLI dan menu."""
    try:
        book = load_playbook_file(path)
    except PlaybookError as exc:
        return {"ok": False, "path": str(path), "problems": [str(exc)]}
    return {"ok": True, "path": str(path), "problems": [],
            "playbook": book}


def list_custom_playbooks(directory=None) -> list[dict]:
    """Playbook lokal pengguna. File rusak dilaporkan, tidak dipakai."""
    directory = custom_playbook_dir(directory)
    result = []
    if not directory.is_dir():
        return result
    for path in sorted(directory.iterdir()):
        if not path.is_file() or \
                path.suffix.lower() not in CUSTOM_EXTENSIONS:
            continue
        checked = validate_playbook_file(path)
        if checked["ok"]:
            book = checked["playbook"]
            result.append({
                "id": book.get("id"), "name": book.get("name"),
                "version": book.get("version") or "1.0.0",
                "app": book.get("app") or book.get("name"),
                "aliases": book.get("aliases") or [],
                "keywords": book.get("keywords") or [],
                "folder": directory.name, "path": str(path),
                "sha256": book.get("sha256"), "size": book.get("size"),
                "cached": True, "source": "custom", "valid": True,
                "problems": [], "playbook": book,
            })
        else:
            result.append({
                "id": _slug(path.stem), "name": path.name,
                "version": "", "app": "", "aliases": [],
                "keywords": [], "folder": directory.name,
                "path": str(path), "cached": True,
                "source": "custom", "valid": False,
                "problems": checked["problems"],
            })
    return result


def import_playbook(source, directory=None,
                    overwrite: bool = False) -> dict:
    """Impor satu custom playbook ke folder lokal pengguna.

    File divalidasi dulu. Nama tujuan dari id playbook.
    Menimpa file lama hanya dengan overwrite eksplisit.
    """
    source = Path(source)
    book = load_playbook_file(source)
    directory = custom_playbook_dir(directory)
    directory.mkdir(parents=True, exist_ok=True)
    suffix = source.suffix.lower()
    target = directory / ("%s%s" % (_slug(book.get("id")), suffix))
    if target.exists() and not overwrite:
        raise PlaybookError(
            "Playbook %s sudah ada di folder lokal. "
            "Pakai overwrite untuk menggantinya." % book.get("id"))
    if source.resolve() != target.resolve():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(source.read_bytes())
        tmp.replace(target)
    imported = load_playbook_file(target)
    return {"ok": True, "playbook": imported, "path": str(target),
            "source": "custom", "version": imported.get("version"),
            "sha256": imported.get("sha256")}


def _custom_entry_for(query: str, directory=None) -> Optional[dict]:
    """Custom playbook menang atas inti: tuning pengguna diutamakan."""
    entries = [entry for entry in list_custom_playbooks(directory)
                if entry.get("valid")]
    if not entries:
        return None
    wanted = _slug(query)
    for entry in entries:
        names = [entry.get("id"), entry.get("name"), entry.get("app")]
        names += list(entry.get("aliases") or [])
        if wanted in {_slug(name) for name in names}:
            return entry
    scored = []
    for entry in entries:
        score = _score_entry(entry, query)
        if score > 0:
            scored.append((score, entry))
    if not scored:
        return None
    scored.sort(key=lambda item: -item[0])
    return scored[0][1]


# --- Playbook tim bersama, folder lokal yang dibagikan tim ---

TEAM_DIR = Path(os.environ.get(
    "AVELO_TEAM_PLAYBOOKS", BASE_DIR / "team-playbooks"))


def team_playbook_dir(path: Optional[Path] = None) -> Path:
    """Folder playbook tim. Arahkan AVELO_TEAM_PLAYBOOKS ke
    folder bersama tim, misalnya folder sinkron atau share
    internal, supaya anggota lain melihat playbook yang sama."""
    return Path(path or os.environ.get("AVELO_TEAM_PLAYBOOKS")
                or TEAM_DIR)


def list_team_playbooks(directory=None) -> list[dict]:
    """Playbook di folder tim. File rusak dilaporkan, tidak dipakai."""
    directory = team_playbook_dir(directory)
    result = []
    if not directory.is_dir():
        return result
    for path in sorted(directory.iterdir()):
        if not path.is_file() or \
                path.suffix.lower() not in CUSTOM_EXTENSIONS:
            continue
        checked = validate_playbook_file(path)
        if checked["ok"]:
            book = checked["playbook"]
            book["source"] = "team"
            result.append({
                "id": book.get("id"), "name": book.get("name"),
                "version": book.get("version") or "1.0.0",
                "app": book.get("app") or book.get("name"),
                "aliases": book.get("aliases") or [],
                "keywords": book.get("keywords") or [],
                "folder": directory.name, "path": str(path),
                "sha256": book.get("sha256"), "size": book.get("size"),
                "cached": True, "source": "team", "valid": True,
                "problems": [], "playbook": book,
            })
        else:
            result.append({
                "id": _slug(path.stem), "name": path.name,
                "version": "", "app": "", "aliases": [],
                "keywords": [], "folder": directory.name,
                "path": str(path), "cached": True,
                "source": "team", "valid": False,
                "problems": checked["problems"],
            })
    return result


def _team_entry_for(query: str, directory=None) -> Optional[dict]:
    entries = [entry for entry in list_team_playbooks(directory)
               if entry.get("valid")]
    if not entries:
        return None
    wanted = _slug(query)
    for entry in entries:
        names = [entry.get("id"), entry.get("name"), entry.get("app")]
        names += list(entry.get("aliases") or [])
        if wanted in {_slug(name) for name in names}:
            return entry
    scored = []
    for entry in entries:
        score = _score_entry(entry, query)
        if score > 0:
            scored.append((score, entry))
    if not scored:
        return None
    scored.sort(key=lambda item: -item[0])
    return scored[0][1]


def share_playbook(source, team_dir=None, custom_dir=None,
                   overwrite: bool = False) -> dict:
    """Bagikan custom playbook ke folder tim bersama.

    source boleh path file atau id custom playbook lokal.
    File divalidasi dulu, termasuk penolakan field rahasia,
    jadi yang dibagikan ke tim selalu playbook yang aman.
    Menimpa file tim lama hanya dengan overwrite eksplisit.
    """
    source_path = Path(source)
    if not source_path.is_file():
        entry = _custom_entry_for(str(source), custom_dir)
        if entry is None:
            raise PlaybookError(
                "Custom playbook tidak ditemukan: %s" % source)
        source_path = Path(entry["path"])
    book = load_playbook_file(source_path)
    directory = team_playbook_dir(team_dir)
    directory.mkdir(parents=True, exist_ok=True)
    suffix = source_path.suffix.lower()
    target = directory / ("%s%s" % (_slug(book.get("id")), suffix))
    if target.exists() and not overwrite \
            and target.resolve() != source_path.resolve():
        raise PlaybookError(
            "Playbook %s sudah ada di folder tim. "
            "Pakai overwrite untuk menggantinya." % book.get("id"))
    if source_path.resolve() != target.resolve():
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(source_path.read_bytes())
        tmp.replace(target)
    shared = load_playbook_file(target)
    shared["source"] = "team"
    return {"ok": True, "playbook": shared, "path": str(target),
            "source": "team", "version": shared.get("version"),
            "sha256": shared.get("sha256")}
