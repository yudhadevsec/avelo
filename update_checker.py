"""Cek update Avelo dari GitHub Releases.

Aturan keamanan:
- Token GitHub hanya dibaca dari env AVELO_GITHUB_TOKEN atau file
  config lokal di luar paket zip. Token tidak pernah ditulis ke
  cache, log, atau paket.
- Repo private tanpa token gagal jujur dengan pesan sederhana.
  Modul ini tidak menebak versi terbaru.
- Download diverifikasi SHA256 dari digest aset release.
  Tanpa digest, instalasi ditolak.
- Instalasi hanya jalan dengan persetujuan pemilik yang eksplisit.
  Update in-place di folder yang sama: staging tersembunyi,
  diterapkan saat menu dibuka sesudah Stop, cadangan satu
  zip untuk rollback. Tidak ada folder versi baru.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_REPO = "yudhadevsec/avelo"
# Cek release GitHub tiap 5 menit. GitHub adalah source of truth.
CHECK_INTERVAL_SECONDS = 5 * 60
API_ROOT = "https://api.github.com"

# File lokal pemilik. Tidak pernah ditimpa update dan tidak pernah
# masuk paket zip.
PRESERVED_FILES = (
    "token.txt", "config.json", "state.json", "pairing.json",
    "clients.json", "tasks.json", "permissions.json",
    "device-rules.json", "language.txt", "menu-mode.txt",
    "update-cache.json", "license.json", "license-salt.txt", "playbook-candidates.json",
    "learned-playbooks.json", "navigation-map.json",
    "agent.log", "audit.jsonl", "sessions.jsonl", "startup.log",
    "avelo.log", "profiles.json", "build-hash.txt",
    "build-version.txt",
)

MESSAGES = {
    "id": {
        "private_no_token": (
            "Update tidak bisa dicek. Repo Avelo masih private dan "
            "token baca GitHub belum dipasang. Pasang "
            "AVELO_GITHUB_TOKEN atau config update lokal, lalu coba lagi."),
        "token_rejected": (
            "Update tidak bisa dicek. Token GitHub ditolak. "
            "Periksa token baca dan akses repo, lalu coba lagi."),
        "network": "Update tidak bisa dicek. Jaringan atau GitHub tidak menjawab.",
        "no_release": "Belum ada release Avelo yang bisa dicek.",
        "up_to_date": "Avelo sudah versi terbaru.",
        "available": "Update Avelo %s tersedia.",
        "current_version": "Versi terpasang: %s",
        "latest_version": "Versi terbaru: %s",
        "whats_new": "Yang baru:",
        "behind": "Versi kamu tertinggal %s.",
        "update_waiting": "Update ini sudah tersedia %s.",
        "skipped": "Versi %s dilewati.",
        "no_digest": (
            "Download ditolak. Release tidak punya digest SHA256 "
            "untuk verifikasi."),
        "hash_mismatch": (
            "Download ditolak. SHA256 tidak cocok dengan digest release."),
        "not_approved": "Instalasi dibatalkan. Persetujuan pemilik belum diberikan.",
        "no_versions": "Tidak ada versi release yang bisa dipilih.",
        "no_prerelease": "Belum ada patch (prerelease) di GitHub.",
        "patch_current": "Sudah versi patch terbaru. Tidak ada patch yang lebih baru dari versi terpasang.",
        "downgrade": "Peringatan downgrade: versi %s lebih lama dari %s.",
    },
    "en": {
        "private_no_token": (
            "Update check failed. The Avelo repo is still private and "
            "no GitHub read token is set. Set AVELO_GITHUB_TOKEN or "
            "the local update config, then try again."),
        "token_rejected": (
            "Update check failed. The GitHub token was rejected. "
            "Check the read token and repo access, then try again."),
        "network": "Update check failed. The network or GitHub did not answer.",
        "no_release": "No Avelo release is available to check yet.",
        "up_to_date": "Avelo is already up to date.",
        "available": "Avelo update %s is available.",
        "current_version": "Current version: %s",
        "latest_version": "Latest version: %s",
        "whats_new": "What's new:",
        "behind": "Your version is %s behind.",
        "update_waiting": "This update has been available for %s.",
        "skipped": "Version %s skipped.",
        "no_digest": (
            "Download refused. The release has no SHA256 digest "
            "to verify against."),
        "hash_mismatch": (
            "Download refused. The SHA256 does not match the release digest."),
        "not_approved": "Install cancelled. Owner approval was not given.",
        "no_versions": "No release version is available to choose.",
        "no_prerelease": "No patch (prerelease) on GitHub yet.",
        "patch_current": "Already on the newest patch. No patch is newer than the installed version.",
        "downgrade": "Downgrade warning: version %s is older than %s.",
    },
}


def message(key: str, lang: str = "id") -> str:
    return MESSAGES.get(lang, MESSAGES["id"]).get(key, MESSAGES["id"][key])


class UpdateError(RuntimeError):
    def __init__(self, key: str, lang: str = "id", detail: str = ""):
        super().__init__(message(key, lang))
        self.key = key
        self.detail = detail


def parse_version(value: str) -> tuple[int, ...]:
    text = str(value or "").strip().lstrip("vV")
    parts = []
    for item in re.split(r"[.\-+]", text):
        if item.isdigit():
            parts.append(int(item))
        elif item:
            break
    return tuple(parts) or (0,)


def normalize_version(value: str) -> str:
    return str(value or "").strip().lstrip("vV")


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def patch_key(value: str) -> tuple:
    """Kunci urutan patch: 1.9.6-dev.3 di atas 1.9.6 stabil.

    Patch diterbitkan sesudah release stabil dengan nomor dasar
    yang sama, jadi akhiran dev.N menaikkan urutan, bukan
    menurunkannya seperti prerelease semver biasa.
    """
    text = normalize_version(value).lower()
    match = re.match(r"^(\d+(?:\.\d+)*)(?:-dev\.(\d+))?$", text)
    if not match:
        return (parse_version(text), 0)
    base = tuple(int(item) for item in match.group(1).split("."))
    return (base, int(match.group(2) or 0))


def installed_patch_version(current_version: str,
                            base_dir=None) -> str:
    """Versi patch terpasang dari penanda build, atau versi stabil."""
    root = Path(base_dir or BASE_DIR)
    for candidate in (root / "build-version.txt",
                      root / "app" / "build-version.txt",
                      root.parent / "build-version.txt"):
        try:
            text = candidate.read_text(
                encoding="utf-8-sig").strip()
        except OSError:
            continue
        if text:
            return normalize_version(text)
    return normalize_version(current_version)


def version_relation(version: str, current: str) -> str:
    """newer, older, atau current terhadap versi terpasang."""
    chosen = parse_version(version)
    installed = parse_version(current)
    if chosen > installed:
        return "newer"
    if chosen < installed:
        return "older"
    return "current"


def parse_datetime(value: Any) -> Optional[datetime]:
    """Tanggal ISO GitHub menjadi datetime UTC, atau None."""
    if isinstance(value, (int, float)) and value:
        return datetime.fromtimestamp(float(value), timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_age(days: Any, lang: str = "id") -> str:
    """Umur dalam hari, bulan, dan tahun. Contoh: 1 tahun 2 bulan."""
    try:
        total = max(0, int(float(days)))
    except (TypeError, ValueError):
        return ""
    if total < 1:
        return "kurang dari sehari" if lang == "id" else "less than a day"
    years, rest = divmod(total, 365)
    months, rest_days = divmod(rest, 30)
    if lang == "id":
        units = ((years, "tahun"), (months, "bulan"), (rest_days, "hari"))
        return " ".join("%d %s" % (value, unit)
                        for value, unit in units if value)
    units = ((years, "year"), (months, "month"), (rest_days, "day"))
    return " ".join(
        "%d %s%s" % (value, unit, "" if value == 1 else "s")
        for value, unit in units if value)


def _clean_summary_line(text: str) -> str:
    text = re.sub(r"!\[[^]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    text = re.sub(r"\s+", " ", text).strip(" \t-*:")
    if len(text) > 160:
        text = text[:157].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
    return text


def summarize_release_notes(body: Any, limit: int = 5) -> list[str]:
    """Ringkasan bersih dari catatan release Markdown.

    Bullet utama diambil lebih dulu. Judul, tautan, hash, nama
    file, dan baris download dibuang supaya notifikasi tetap
    singkat dan mudah dibaca.
    """
    text = re.sub(r"```.*?```", "", str(body or ""), flags=re.S)
    bullets: list[str] = []
    paragraphs: list[str] = []
    skip_words = ("sha256", "full changelog", "full notes", "download",
                  "browser_download_url", ".zip", "asset digest")
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        bullet = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", line)
        candidate = _clean_summary_line(bullet.group(1) if bullet else line)
        lowered = candidate.lower()
        if len(candidate) < 8 or any(word in lowered for word in skip_words):
            continue
        target = bullets if bullet else paragraphs
        if candidate.lower() not in {item.lower() for item in target}:
            target.append(candidate)
    chosen = bullets or paragraphs
    return chosen[:max(1, int(limit))]


def _age_fields(published_at: str, current_published_at: str,
                now: Optional[float] = None) -> dict:
    latest_date = parse_datetime(published_at)
    current_date = parse_datetime(current_published_at)
    behind_days = None
    if latest_date and current_date:
        behind_days = max(0, (latest_date - current_date).days)
    update_age_days = None
    if latest_date:
        moment = (datetime.fromtimestamp(now, timezone.utc)
                  if now is not None else datetime.now(timezone.utc))
        update_age_days = max(0, (moment - latest_date).days)
    age_days = behind_days if behind_days is not None else update_age_days
    return {
        "current_published_at": current_published_at or "",
        "behind_days": behind_days,
        "update_age_days": update_age_days,
        "age_days": age_days,
        "far_behind": bool(age_days is not None and age_days >= 30),
    }


def format_update_notification(result: dict, lang: str = "id") -> str:
    """Notifikasi versi baru: versi, umur tertinggal, ringkasan."""
    latest = str(result.get("latest_version") or "")
    current = str(result.get("current_version") or "")
    lines = [message("available", lang) % latest]
    if current:
        lines.append(message("current_version", lang) % current)
    if latest:
        lines.append(message("latest_version", lang) % latest)
    behind_days = result.get("behind_days")
    if behind_days is not None and int(behind_days) >= 1:
        lines.append(message("behind", lang)
                     % format_age(behind_days, lang))
    elif result.get("update_age_days") is not None \
            and int(result["update_age_days"]) >= 30:
        lines.append(message("update_waiting", lang)
                     % format_age(result["update_age_days"], lang))
    summary = result.get("summary_lines") or []
    if isinstance(summary, str):
        summary = [summary]
    summary = [str(item).strip() for item in summary if str(item).strip()]
    if summary:
        lines.append(message("whats_new", lang))
        lines.extend("- " + item for item in summary[:5])
    return "\n".join(lines)


def user_config_dir() -> Path:
    """Folder config lokal di luar folder Avelo dan di luar zip."""
    override = os.environ.get("AVELO_UPDATE_CONFIG", "").strip()
    if override:
        return Path(override).expanduser().parent
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "Avelo"
    return Path.home() / ".avelo"


def update_config_path() -> Path:
    override = os.environ.get("AVELO_UPDATE_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    return user_config_dir() / "update.json"


def cache_path() -> Path:
    override = os.environ.get("AVELO_UPDATE_CACHE", "").strip()
    if override:
        return Path(override).expanduser()
    return BASE_DIR / "update-cache.json"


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
    if os.name != "nt":
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
    tmp.replace(path)


def github_settings(config_path: Optional[Path] = None) -> dict:
    """Repo dan token baca. Env menang atas config lokal.

    Nilai token tidak pernah dikembalikan ke pemanggil selain
    fungsi internal download dan fetch di modul ini.
    """
    config = _read_json(config_path or update_config_path())
    repo = (os.environ.get("AVELO_GITHUB_REPO", "").strip()
            or str(config.get("repo") or "").strip()
            or DEFAULT_REPO)
    token = (os.environ.get("AVELO_GITHUB_TOKEN", "").strip()
             or str(config.get("github_token") or "").strip())
    return {"repo": repo, "token": token, "has_token": bool(token)}


def _headers(token: str) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Avelo-Update-Checker",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def fetch_latest_release(repo: str, token: str = "",
                         opener: Optional[Callable] = None,
                         timeout: int = 10) -> dict:
    url = "%s/repos/%s/releases/latest" % (API_ROOT, repo)
    request = urllib.request.Request(url, headers=_headers(token))
    open_url = opener or (lambda req: urllib.request.urlopen(req, timeout=timeout))
    with open_url(request) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Respons release tidak valid.")
    return data


def fetch_release_by_tag(repo: str, tag: str, token: str = "",
                         opener: Optional[Callable] = None,
                         timeout: int = 10) -> dict:
    url = "%s/repos/%s/releases/tags/%s" % (
        API_ROOT, repo, urllib.parse.quote(tag, safe=""))
    request = urllib.request.Request(url, headers=_headers(token))
    open_url = opener or (lambda req: urllib.request.urlopen(req, timeout=timeout))
    with open_url(request) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Respons release tidak valid.")
    return data


def fetch_releases(repo: str, token: str = "",
                   opener: Optional[Callable] = None,
                   timeout: int = 10, per_page: int = 30) -> list:
    """Daftar release GitHub, terbaru dulu, untuk tukar versi."""
    url = "%s/repos/%s/releases?per_page=%d" % (
        API_ROOT, repo, max(1, min(100, int(per_page))))
    request = urllib.request.Request(url, headers=_headers(token))
    open_url = opener or (lambda req: urllib.request.urlopen(req, timeout=timeout))
    with open_url(request) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, list):
        raise ValueError("Respons daftar release tidak valid.")
    return [item for item in data if isinstance(item, dict)]


def version_entry(release: dict, current_version: str,
                  is_latest: bool = False) -> Optional[dict]:
    version = normalize_version(
        release.get("tag_name") or release.get("name") or "")
    if not version or release.get("draft"):
        return None
    summary_lines = summarize_release_notes(release.get("body") or "")
    return {
        "version": version,
        "tag": str(release.get("tag_name") or ("v" + version)),
        "published_at": str(release.get("published_at") or ""),
        "prerelease": bool(release.get("prerelease")),
        "html_url": str(release.get("html_url") or ""),
        "asset": select_asset(release, version),
        "summary": "\n".join(summary_lines),
        "summary_lines": summary_lines,
        "relation": version_relation(version, current_version),
        "is_current": version_relation(version, current_version) == "current",
        "is_latest": bool(is_latest),
        "downgrade": version_relation(version, current_version) == "older",
    }


def list_versions(current_version: str, lang: str = "id",
                  config_file: Optional[Path] = None,
                  fetcher: Optional[Callable] = None) -> dict:
    """Versi lama dan baru yang bisa dipilih pemilik.

    Draft dibuang. Urutan versi tertinggi dulu, bukan urutan
    tanggal, supaya pilihan upgrade dan downgrade jelas.
    Tanpa token pada repo private gagal jujur, sama seperti
    cek update. Token tidak pernah masuk hasil.
    """
    settings = github_settings(config_file)
    try:
        if fetcher is not None:
            releases = fetcher(settings["repo"], settings["token"])
        else:
            releases = fetch_releases(settings["repo"], settings["token"])
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403) and settings["has_token"]:
            key = "token_rejected"
        elif exc.code in (401, 403, 404):
            key = "private_no_token"
        else:
            key = "network"
        return {"ok": False, "status": "error", "error_key": key,
                "current_version": current_version, "versions": [],
                "message": message(key, lang)}
    except Exception:
        return {"ok": False, "status": "error", "error_key": "network",
                "current_version": current_version, "versions": [],
                "message": message("network", lang)}
    entries = []
    seen = set()
    for release in releases or []:
        entry = version_entry(release, current_version)
        if entry and entry["version"] not in seen:
            seen.add(entry["version"])
            entries.append(entry)
    entries.sort(key=lambda item: parse_version(item["version"]),
                 reverse=True)
    if entries:
        entries[0]["is_latest"] = True
    if not entries:
        return {"ok": False, "status": "error", "error_key": "no_versions",
                "current_version": current_version, "versions": [],
                "message": message("no_versions", lang)}
    return {"ok": True, "status": "ok",
            "current_version": current_version,
            "latest_version": entries[0]["version"],
            "versions": entries, "repo": settings["repo"],
            "has_token": settings["has_token"]}


def fetch_checksum_sha256(asset: dict, config_file=None,
                          opener=None, timeout: int = 30) -> str:
    """SHA256 dari file checksum asset, untuk release tanpa digest."""
    settings = github_settings(config_file)
    use_api = bool(settings["token"] and asset.get("checksum_api_url"))
    url = asset.get("checksum_api_url") if use_api else asset.get(
        "checksum_url")
    if not url:
        return ""
    headers = _headers(settings["token"])
    if use_api:
        headers["Accept"] = "application/octet-stream"
    request = urllib.request.Request(url, headers=headers)
    open_url = opener or (
        lambda req: urllib.request.urlopen(req, timeout=timeout))
    with open_url(request) as response:
        text = response.read(65536).decode("utf-8", "replace")
    name = str(asset.get("name") or "")
    for line in text.splitlines():
        match = re.search(r"\b([0-9a-fA-F]{64})\b", line)
        if match and (not name or name in line or len(
                text.strip().splitlines()) == 1):
            return match.group(1).lower()
    match = re.search(r"\b([0-9a-fA-F]{64})\b", text)
    return match.group(1).lower() if match else ""


def latest_prerelease(current_version: str, lang: str = "id",
                      config_file=None, fetcher=None,
                      checksum_fetcher=None,
                      installed_version: str = "") -> dict:
    """Patch resmi terbaru dari channel prerelease GitHub.

    Release stabil dan draft tidak pernah dipilih. Patch yang
    tidak lebih baru dari versi terpasang tidak ditawarkan lagi.
    Tanpa asset zip atau tanpa SHA256 yang bisa diverifikasi,
    gagal jujur.
    """
    settings = github_settings(config_file)
    try:
        if fetcher is not None:
            releases = fetcher(settings["repo"], settings["token"])
        else:
            releases = fetch_releases(settings["repo"],
                                      settings["token"])
    except urllib.error.HTTPError as exc:
        key = ("token_rejected" if exc.code in (401, 403)
               and settings["has_token"] else
               "private_no_token" if exc.code in (401, 403, 404)
               else "network")
        return {"ok": False, "status": "error", "error_key": key,
                "current_version": current_version,
                "message": message(key, lang)}
    except Exception:
        return {"ok": False, "status": "error", "error_key": "network",
                "current_version": current_version,
                "message": message("network", lang)}
    installed = installed_version or installed_patch_version(
        current_version)
    candidates = [item for item in releases or []
                  if isinstance(item, dict) and item.get("prerelease")
                  and not item.get("draft")]
    newer = [item for item in candidates
             if patch_key(item.get("tag_name") or "")
             > patch_key(installed)]
    if candidates and not newer:
        return {"ok": False, "status": "up_to_date",
                "error_key": "patch_current",
                "current_version": current_version,
                "installed_version": installed,
                "message": message("patch_current", lang)}
    candidates = newer
    candidates.sort(
        key=lambda item: (patch_key(item.get("tag_name") or ""),
                          str(item.get("published_at") or "")),
        reverse=True)
    for release in candidates:
        entry = version_entry(release, current_version)
        if not entry or not entry.get("asset"):
            continue
        asset = entry["asset"]
        if not asset.get("sha256") and asset.get("checksum_url"):
            try:
                fetch = checksum_fetcher or fetch_checksum_sha256
                asset["sha256"] = fetch(asset)
            except Exception:
                asset["sha256"] = ""
        if not asset.get("sha256"):
            return {"ok": False, "status": "error",
                    "error_key": "no_digest",
                    "current_version": current_version,
                    "message": message("no_digest", lang)}
        entry["channel"] = "patch"
        return {"ok": True, "status": "ok",
                "current_version": current_version,
                "patch": entry, "repo": settings["repo"]}
    return {"ok": False, "status": "error",
            "error_key": "no_prerelease",
            "current_version": current_version,
            "message": message("no_prerelease", lang)}


def select_asset(release: dict, version: str) -> Optional[dict]:
    assets = [item for item in release.get("assets") or []
              if isinstance(item, dict)]
    zips = [item for item in assets
            if str(item.get("name") or "").lower().endswith(".zip")]
    if not zips:
        return None

    def rank(item: dict) -> tuple:
        name = str(item.get("name") or "").lower()
        return (0 if version.lower() in name else 1,
                0 if name.startswith("avelo-") else 1,
                name)

    chosen = sorted(zips, key=rank)[0]
    checksum = next((item for item in assets
                     if str(item.get("name") or "").lower().endswith(
                         (".sha256", ".sha256.txt", "checksums.txt"))),
                    None)
    digest = str(chosen.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[len("sha256:"):]
    return {
        "name": str(chosen.get("name") or ""),
        "url": str(chosen.get("browser_download_url") or ""),
        "api_url": str(chosen.get("url") or ""),
        "size": int(chosen.get("size") or 0),
        "sha256": digest if re.fullmatch(r"[0-9a-f]{64}", digest) else "",
        "checksum_name": str((checksum or {}).get("name") or ""),
        "checksum_url": str((checksum or {}).get(
            "browser_download_url") or ""),
        "checksum_api_url": str((checksum or {}).get("url") or ""),
    }


def hash_prefix(value) -> str:
    """7 karakter hash pertama, pembanding build yang ringkas."""
    text = str(value or "").strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):]
    return text[:7] if re.fullmatch(r"[0-9a-f]{7,64}", text) else ""


def local_build_hash(base_dir=None) -> str:
    """Hash zip build terpasang, ditulis installer saat update.

    Tanpa file ini hash lokal tidak diketahui dan perbandingan
    hash dilewati jujur, bukan ditebak.
    """
    root = Path(base_dir or BASE_DIR)
    for candidate in (root / "build-hash.txt",
                      root.parent / "build-hash.txt"):
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if hash_prefix(text):
            return text.lower().replace("sha256:", "")
    return ""


def release_result(release: dict, current_version: str,
                   lang: str = "id",
                   current_published_at: str = "",
                   now: Optional[float] = None,
                   current_hash: str = "") -> dict:
    latest = normalize_version(release.get("tag_name") or release.get("name") or "")
    if not latest:
        raise UpdateError("no_release", lang)
    asset = select_asset(release, latest)
    # Versi sama tetapi 7 hash pertama beda berarti build baru di
    # GitHub. GitHub release adalah source of truth.
    remote_hash = (asset or {}).get("sha256") or ""
    hash_changed = bool(
        normalize_version(latest) == normalize_version(current_version)
        and hash_prefix(current_hash) and hash_prefix(remote_hash)
        and hash_prefix(current_hash) != hash_prefix(remote_hash))
    available = is_newer(latest, current_version) or hash_changed
    published_at = str(release.get("published_at") or "")
    current_published_at = str(
        current_published_at
        or release.get("current_published_at") or "")
    summary_lines = summarize_release_notes(release.get("body") or "")
    result = {
        "ok": True,
        "status": "update_available" if available else "up_to_date",
        "current_version": current_version,
        "latest_version": latest,
        "update_available": available,
        "hash_changed": hash_changed,
        "current_hash_prefix": hash_prefix(current_hash),
        "latest_hash_prefix": hash_prefix(remote_hash),
        "asset": asset,
        "html_url": str(release.get("html_url") or ""),
        "published_at": published_at,
        "summary": "\n".join(summary_lines),
        "summary_lines": summary_lines,
        "message": (message("available", lang) % latest if available
                    else message("up_to_date", lang)),
    }
    result.update(_age_fields(published_at, current_published_at, now))
    if available:
        result["notification"] = format_update_notification(result, lang)
    else:
        result["notification"] = result["message"]
    return result


def check_for_update(current_version: str, lang: str = "id",
                     force: bool = False,
                     cache_file: Optional[Path] = None,
                     config_file: Optional[Path] = None,
                     fetcher: Optional[Callable] = None,
                     current_fetcher: Optional[Callable] = None,
                     now: Optional[float] = None) -> dict:
    """Cek release terbaru tiap 5 menit tanpa force.

    Hasil dan kegagalan sama sama dicache 5 menit supaya menu tidak
    menembak GitHub berulang. Versi yang dilewati pemilik tidak
    ditawarkan lagi.
    """
    cache_file = cache_file or cache_path()
    now = time.time() if now is None else now
    cache = _read_json(cache_file)
    skipped = str(cache.get("skipped_version") or "")
    last_check = float(cache.get("checked_at") or 0)
    if not force and cache.get("result") and now - last_check < CHECK_INTERVAL_SECONDS:
        result = dict(cache["result"])
        result["from_cache"] = True
        result["checked_at"] = last_check
        result.setdefault("summary", "")
        result.setdefault("summary_lines", [])
        if result.get("latest_version") and result["latest_version"] == skipped:
            result["status"] = "skipped"
            result["update_available"] = False
            result["message"] = message("skipped", lang) % skipped
        elif result.get("update_available"):
            result["notification"] = format_update_notification(result, lang)
        return result

    settings = github_settings(config_file)
    try:
        if fetcher is not None:
            release = fetcher(settings["repo"], settings["token"])
        else:
            release = fetch_latest_release(settings["repo"], settings["token"])
        result = release_result(release, current_version, lang, now=now,
                                current_hash=local_build_hash())
        if result.get("update_available") \
                and not result.get("current_published_at"):
            # Tanggal release versi terpasang memberi umur
            # ketertinggalan yang sebenarnya. Gagal mengambilnya
            # tidak menggagalkan notifikasi update.
            try:
                if current_fetcher is not None:
                    current_release = current_fetcher(
                        settings["repo"], settings["token"],
                        current_version)
                elif fetcher is None:
                    current_release = fetch_release_by_tag(
                        settings["repo"],
                        "v" + normalize_version(current_version),
                        settings["token"])
                else:
                    current_release = {}
                current_published = str(
                    (current_release or {}).get("published_at") or "")
                if current_published:
                    result.update(_age_fields(
                        result.get("published_at") or "",
                        current_published, now))
                    result["notification"] = format_update_notification(
                        result, lang)
            except Exception:
                pass
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403) and settings["has_token"]:
            key = "token_rejected"
        elif exc.code in (401, 403, 404):
            key = "private_no_token"
        else:
            key = "network"
        result = {"ok": False, "status": "error", "error_key": key,
                  "current_version": current_version,
                  "latest_version": "", "update_available": False,
                  "asset": None, "message": message(key, lang)}
    except UpdateError as exc:
        result = {"ok": False, "status": "error", "error_key": exc.key,
                  "current_version": current_version,
                  "latest_version": "", "update_available": False,
                  "asset": None, "message": str(exc)}
    except Exception:
        result = {"ok": False, "status": "error", "error_key": "network",
                  "current_version": current_version,
                  "latest_version": "", "update_available": False,
                  "asset": None, "message": message("network", lang)}

    result["from_cache"] = False
    result["checked_at"] = now
    result["repo"] = settings["repo"]
    result["has_token"] = settings["has_token"]
    if result.get("latest_version") and result["latest_version"] == skipped:
        result["status"] = "skipped"
        result["update_available"] = False
        result["message"] = message("skipped", lang) % skipped
    cache.update({"checked_at": now, "result": {
        key: result.get(key) for key in (
            "ok", "status", "error_key", "current_version",
            "latest_version", "update_available", "asset",
            "html_url", "published_at", "current_published_at",
            "summary", "summary_lines", "behind_days",
            "update_age_days", "age_days", "far_behind",
            "notification", "message", "repo", "has_token",
            "hash_changed", "current_hash_prefix",
            "latest_hash_prefix")}})
    try:
        _write_json(cache_file, cache)
    except OSError:
        pass
    return result


def skip_version(version: str, cache_file: Optional[Path] = None) -> dict:
    cache_file = cache_file or cache_path()
    cache = _read_json(cache_file)
    cache["skipped_version"] = normalize_version(version)
    _write_json(cache_file, cache)
    return {"ok": True, "skipped_version": cache["skipped_version"]}


def mark_later(cache_file: Optional[Path] = None,
               now: Optional[float] = None) -> dict:
    """Nanti: tidak mengubah apa apa. Cache 5 menit menahan prompt."""
    cache_file = cache_file or cache_path()
    cache = _read_json(cache_file)
    cache["later_at"] = time.time() if now is None else now
    try:
        _write_json(cache_file, cache)
    except OSError:
        pass
    return {"ok": True, "later_at": cache["later_at"]}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str, lang: str = "id") -> str:
    expected = str(expected or "").strip().lower()
    if expected.startswith("sha256:"):
        expected = expected[len("sha256:"):]
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise UpdateError("no_digest", lang)
    actual = sha256_file(path)
    if actual != expected:
        raise UpdateError("hash_mismatch", lang)
    return actual


def download_asset(asset: dict, dest_dir: Path, lang: str = "id",
                   config_file: Optional[Path] = None,
                   opener: Optional[Callable] = None,
                   timeout: int = 120) -> dict:
    """Download zip release dan verifikasi SHA256 digest.

    Aset repo private diunduh lewat API URL dengan Accept
    application/octet-stream dan token baca lokal.
    """
    if not asset or not asset.get("sha256"):
        raise UpdateError("no_digest", lang)
    settings = github_settings(config_file)
    use_api = bool(settings["token"] and asset.get("api_url"))
    url = asset["api_url"] if use_api else asset.get("url")
    if not url:
        raise UpdateError("network", lang)
    headers = _headers(settings["token"])
    if use_api:
        headers["Accept"] = "application/octet-stream"
    request = urllib.request.Request(url, headers=headers)
    open_url = opener or (lambda req: urllib.request.urlopen(req, timeout=timeout))
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = Path(str(asset.get("name") or "Avelo-update.zip")).name
    target = dest_dir / name
    partial = target.with_suffix(target.suffix + ".part")
    try:
        with open_url(request) as response, partial.open("wb") as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
        actual = verify_sha256(partial, asset["sha256"], lang)
        partial.replace(target)
    except BaseException:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {"ok": True, "path": str(target), "sha256": actual,
            "size": target.stat().st_size, "name": name}


def _safe_zip_members(archive: zipfile.ZipFile) -> list[str]:
    names = []
    for info in archive.infolist():
        name = info.filename.replace("\\", "/")
        if not name or name.endswith("/"):
            continue
        parts = [part for part in name.split("/") if part not in ("", ".")]
        if name.startswith("/") or ".." in parts or re.match(r"^[A-Za-z]:", name):
            raise ValueError("Isi zip tidak aman: %s" % info.filename)
        # Tolak symlink di dalam zip.
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise ValueError("Isi zip tidak aman: symlink %s" % info.filename)
        names.append(name)
    return names


UPDATE_DIR_NAME = ".avelo-update"
_OWNER_DIRS = ("custom-playbooks", "team-playbooks")
_SKIP_DIRS = (UPDATE_DIR_NAME, "updates", "__pycache__")


def install_root(current_dir: Path) -> Path:
    """Folder instalasi: induk app/, atau folder itu sendiri."""
    current = Path(current_dir).resolve()
    if current.name == "app" and (current.parent / "Start.bat").exists():
        return current.parent
    return current


def _is_owner_file(relative: str) -> bool:
    parts = relative.replace("\\", "/").split("/")
    if parts[0] in _SKIP_DIRS:
        return True
    if parts[0] in _OWNER_DIRS:
        return True
    if len(parts) >= 2 and parts[0] == "app" \
            and parts[1] in _OWNER_DIRS:
        return True
    if len(parts) == 1 and parts[0] in PRESERVED_FILES:
        return True
    if len(parts) == 2 and parts[0] == "app" \
            and parts[1] in PRESERVED_FILES:
        return True
    return False


def _program_files(root: Path) -> list[str]:
    out = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if _is_owner_file(relative):
            continue
        if relative.endswith(".avelo-old"):
            continue
        out.append(relative)
    return out


def _extract_zip(zip_path: Path, staging: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as archive:
        names = _safe_zip_members(archive)
        roots = {name.split("/")[0] for name in names}
        strip_root = ""
        if len(roots) == 1 and all("/" in name for name in names):
            strip_root = roots.pop() + "/"
        written = []
        for name in names:
            relative = name[len(strip_root):] if strip_root else name
            if not relative or _is_owner_file(relative):
                continue
            destination = (staging / relative).resolve()
            if staging.resolve() not in destination.parents:
                raise ValueError("Isi zip tidak aman: %s" % name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, \
                    destination.open("wb") as handle:
                shutil.copyfileobj(source, handle, length=1024 * 1024)
            written.append(relative)
    return written


def _valid_tree(tree: Path) -> bool:
    if (tree / "app" / "agent.py").exists():
        return (tree / "Start.bat").exists()
    return (tree / "agent.py").exists() and (tree / "Start.bat").exists()


def install_update(zip_path: Path, current_dir: Path, version: str,
                   approved: bool = False, expected_sha256: str = "",
                   lang: str = "id",
                   target_dir: Optional[Path] = None) -> dict:
    """Siapkan update in-place di folder instalasi yang sama.

    Zip diverifikasi, dibuka ke staging tersembunyi
    .avelo-update, lalu penanda tertunda ditulis. File yang
    sedang dipakai tidak disentuh. Pemilik Stop Avelo, membuka
    menu lagi menerapkan update sebelum agent jalan. Tidak ada
    folder Avelo-vX baru.
    """
    if not approved:
        raise UpdateError("not_approved", lang)
    zip_path = Path(zip_path)
    root = Path(target_dir).resolve() if target_dir else \
        install_root(current_dir)
    version = normalize_version(version)
    if expected_sha256:
        verify_sha256(zip_path, expected_sha256, lang)
    update_dir = root / UPDATE_DIR_NAME
    staging = update_dir / "staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        _extract_zip(zip_path, staging)
        if not _valid_tree(staging):
            raise ValueError(
                "Paket update tidak lengkap. agent.py atau "
                "Start.bat hilang.")
        marker = {
            "version": version,
            "sha256": expected_sha256.strip().lower(),
            "staged_at": datetime.now(timezone.utc).isoformat(),
        }
        (update_dir / "pending.json").write_text(
            json.dumps(marker, indent=2) + "\n", encoding="utf-8")
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        (update_dir / "pending.json").unlink(missing_ok=True)
        raise
    return {
        "ok": True,
        "version": version,
        "installed_to": str(root),
        "pending_restart": True,
        "rollback_backup": str(update_dir / "backup.zip"),
        "next_step": (
            "Stop Avelo, tutup menu, lalu buka Start.bat lagi di "
            "folder yang sama. Update diterapkan sebelum agent "
            "jalan, lalu Start seperti biasa."
            if lang == "id" else
            "Stop Avelo, close the menu, then open Start.bat again "
            "in the same folder. The update applies before the "
            "agent starts, then Start as usual."),
    }


def _pid_alive(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(
            0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _agent_running(root: Path) -> bool:
    for candidate in (root / "app" / "agent.pid",
                      root / "app" / "watchdog.pid",
                      root / "agent.pid"):
        try:
            pid = int(candidate.read_text(
                encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if _pid_alive(pid):
            return True
    return False


def _replace_file(source: Path, destination: Path) -> None:
    """Ganti file, termasuk exe/dll yang sedang dipakai Windows.

    File terkunci digeser jadi .avelo-old dulu, Windows
    mengizinkan rename exe yang berjalan, lalu file baru masuk.
    Sisa .avelo-old dibersihkan start berikutnya.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(source, destination)
        return
    except PermissionError:
        pass
    old = destination.with_name(destination.name + ".avelo-old")
    old.unlink(missing_ok=True)
    destination.replace(old)
    shutil.copy2(source, destination)


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        old = path.with_name(path.name + ".avelo-old")
        old.unlink(missing_ok=True)
        path.replace(old)


def _backup_current(root: Path, backup: Path) -> None:
    temporary = backup.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w",
                         zipfile.ZIP_DEFLATED) as archive:
        for relative in _program_files(root):
            archive.write(root / relative, relative)
    temporary.replace(backup)


def _restore_backup(root: Path, backup: Path) -> None:
    staging = root / UPDATE_DIR_NAME / "rollback-staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        names = _extract_zip(backup, staging)
        for relative in names:
            _replace_file(staging / relative, root / relative)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def apply_pending_update(current_dir: Path,
                         lang: str = "id") -> dict:
    """Terapkan update tertunda in-place sebelum agent jalan.

    Agent masih jalan berarti ditunda jujur, penanda tetap ada.
    Gagal di tengah berarti pulih dari cadangan satu zip dan
    staging dibersihkan, instalasi lama tetap jalan.
    """
    root = install_root(current_dir)
    update_dir = root / UPDATE_DIR_NAME
    marker_path = update_dir / "pending.json"
    staging = update_dir / "staging"
    for old in root.rglob("*.avelo-old"):
        try:
            old.unlink()
        except OSError:
            pass
    if not marker_path.exists():
        return {"ok": True, "applied": False}
    try:
        marker = json.loads(marker_path.read_text(
            encoding="utf-8-sig"))
    except (OSError, ValueError):
        marker = {}
    if _agent_running(root):
        return {"ok": False, "applied": False,
                "deferred": True,
                "version": marker.get("version") or "",
                "message": (
                    "Update tertunda. Stop Avelo dulu, tutup menu, "
                    "lalu buka Start.bat lagi di folder yang sama."
                    if lang == "id" else
                    "Update pending. Stop Avelo first, close the "
                    "menu, then open Start.bat again in the same "
                    "folder.")}
    if not _valid_tree(staging):
        shutil.rmtree(staging, ignore_errors=True)
        marker_path.unlink(missing_ok=True)
        return {"ok": False, "applied": False,
                "message": (
                    "Paket update tertunda rusak dan dibersihkan. "
                    "Instalasi sekarang tidak berubah."
                    if lang == "id" else
                    "The pending update package was damaged and "
                    "cleaned up. The current install is unchanged.")}
    backup = update_dir / "backup.zip"
    try:
        _backup_current(root, backup)
        new_files = set(_program_files(staging))
        for relative in sorted(new_files):
            _replace_file(staging / relative, root / relative)
        for relative in _program_files(root):
            if relative not in new_files:
                _remove_file(root / relative)
        sha = str(marker.get("sha256") or "")
        app_dir = root / "app" if (root / "app").is_dir() else root
        if sha:
            (app_dir / "build-hash.txt").write_text(
                sha + "\n", encoding="utf-8")
        if marker.get("version"):
            (app_dir / "build-version.txt").write_text(
                str(marker["version"]) + "\n", encoding="utf-8")
        (update_dir / "rollback.json").write_text(json.dumps({
            "version": marker.get("version") or "",
            "backup": "backup.zip",
            "applied_at": datetime.now(timezone.utc).isoformat(),
        }, indent=2) + "\n", encoding="utf-8")
    except BaseException as exc:
        try:
            if backup.exists():
                _restore_backup(root, backup)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            marker_path.unlink(missing_ok=True)
        return {"ok": False, "applied": False,
                "rolled_back": True,
                "message": (
                    "Update gagal (%s). Versi sebelumnya dipulihkan, "
                    "instalasi tetap jalan." % exc
                    if lang == "id" else
                    "Update failed (%s). The previous version was "
                    "restored and the install still works." % exc)}
    shutil.rmtree(staging, ignore_errors=True)
    marker_path.unlink(missing_ok=True)
    return {"ok": True, "applied": True,
            "version": marker.get("version") or "",
            "installed_to": str(root),
            "message": (
                "Update %s terpasang di folder yang sama. "
                "Cadangan versi sebelumnya ada di %s."
                % (marker.get("version") or "", backup)
                if lang == "id" else
                "Update %s installed in the same folder. The "
                "previous version backup is at %s."
                % (marker.get("version") or "", backup))}


def rollback_update(current_dir: Path, lang: str = "id") -> dict:
    """Pulihkan versi sebelumnya dari cadangan satu zip."""
    root = install_root(current_dir)
    update_dir = root / UPDATE_DIR_NAME
    backup = update_dir / "backup.zip"
    if _agent_running(root):
        return {"ok": False, "message": (
            "Stop Avelo dulu sebelum rollback."
            if lang == "id" else
            "Stop Avelo before rolling back.")}
    if not backup.exists():
        return {"ok": False, "message": (
            "Belum ada cadangan rollback."
            if lang == "id" else "No rollback backup yet.")}
    _restore_backup(root, backup)
    shutil.rmtree(update_dir / "staging", ignore_errors=True)
    (update_dir / "pending.json").unlink(missing_ok=True)
    return {"ok": True, "rolled_back": True,
            "message": (
                "Versi sebelumnya dipulihkan di folder yang sama."
                if lang == "id" else
                "The previous version was restored in the same "
                "folder.")}
