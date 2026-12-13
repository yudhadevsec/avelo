"""Peta navigasi menu per aplikasi.

Jalur yang berhasil dicatat lokal di navigation-map.json.
Rencana berikutnya memakai jalur berhasil tercepat dulu.
Bila elemen berubah dan jalur lama gagal, fallback OCR dipakai
dan kegagalan dicatat supaya jalur rusak tidak dipilih terus.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parent
MAP_FILE = Path(os.environ.get(
    "AVELO_NAVIGATION_MAP", BASE_DIR / "navigation-map.json"))
MAX_ROUTES_PER_GOAL = 10


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def normalize_step(step: Any) -> dict:
    if isinstance(step, dict):
        return {
            "action": str(step.get("action") or "click")[:40],
            "element": str(step.get("element") or step.get("text") or "")[:200],
            "detection": str(step.get("detection") or "ui_tree")[:40],
        }
    return {"action": "click", "element": str(step or "")[:200],
            "detection": "ui_tree"}


class NavigationMap:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or MAP_FILE

    def _data(self) -> dict:
        data = _read(self.path)
        if not isinstance(data.get("apps"), dict):
            data["apps"] = {}
        return data

    def _routes(self, data: dict, app: str, goal: str) -> list[dict]:
        apps = data["apps"].setdefault(_key(app), {})
        routes = apps.setdefault(_key(goal), [])
        return routes if isinstance(routes, list) else []

    def record_success(self, app: str, goal: str, path: list,
                       duration_ms: Optional[float] = None,
                       detection: str = "") -> dict:
        if not _key(app) or not _key(goal):
            raise ValueError("app dan goal wajib diisi.")
        steps = [normalize_step(step) for step in path or []]
        steps = [step for step in steps if step["element"]]
        if not steps:
            raise ValueError("Jalur berhasil wajib punya langkah.")
        data = self._data()
        routes = self._routes(data, app, goal)
        signature = json.dumps(steps, sort_keys=True)
        now = time.time()
        for route in routes:
            if json.dumps(route.get("steps") or [], sort_keys=True) == signature:
                route["success_count"] = int(route.get("success_count") or 0) + 1
                route["last_success_at"] = now
                if duration_ms is not None:
                    best = route.get("best_duration_ms")
                    route["best_duration_ms"] = (
                        float(duration_ms) if best is None
                        else min(float(best), float(duration_ms)))
                if detection:
                    route["detection"] = detection
                self._save(data, app, goal, routes)
                return route
        route = {
            "app": str(app), "goal": str(goal), "steps": steps,
            "detection": detection or steps[0]["detection"],
            "success_count": 1, "failure_count": 0,
            "best_duration_ms": (float(duration_ms)
                                 if duration_ms is not None else None),
            "created_at": now, "last_success_at": now,
            "last_failure_at": None,
        }
        routes.append(route)
        self._save(data, app, goal, routes)
        return route

    def record_failure(self, app: str, goal: str,
                       steps: Optional[list] = None) -> dict:
        """Catat jalur lama gagal, misalnya elemen berubah."""
        data = self._data()
        routes = self._routes(data, app, goal)
        signature = None
        if steps:
            signature = json.dumps(
                [normalize_step(step) for step in steps], sort_keys=True)
        changed = 0
        for route in routes:
            if signature and json.dumps(
                    route.get("steps") or [], sort_keys=True) != signature:
                continue
            route["failure_count"] = int(route.get("failure_count") or 0) + 1
            route["last_failure_at"] = time.time()
            changed += 1
            if signature:
                break
        self._save(data, app, goal, routes)
        return {"ok": True, "routes_marked": changed,
                "fallback": self.fallback_step(goal)}

    def _save(self, data: dict, app: str, goal: str,
              routes: list[dict]) -> None:
        routes.sort(key=self._rank)
        data["apps"][_key(app)][_key(goal)] = routes[:MAX_ROUTES_PER_GOAL]
        _write(self.path, data)

    @staticmethod
    def _rank(route: dict) -> tuple:
        failures = int(route.get("failure_count") or 0)
        successes = int(route.get("success_count") or 0)
        duration = route.get("best_duration_ms")
        # Jalur yang sering gagal turun peringkat. Di antara yang
        # sehat, yang tercepat menang.
        return (failures - successes,
                float(duration) if duration is not None else 1e12,
                -successes)

    def routes(self, app: str, goal: str) -> list[dict]:
        data = self._data()
        routes = self._routes(data, app, goal)
        return sorted(routes, key=self._rank)

    def best_route(self, app: str, goal: str) -> Optional[dict]:
        routes = self.routes(app, goal)
        return routes[0] if routes else None

    @staticmethod
    def fallback_step(goal: str) -> dict:
        return {
            "action": "find_text",
            "element": str(goal or ""),
            "detection": "ocr",
            "note": ("Elemen berubah atau jalur lama gagal. "
                     "Cari teks target dengan OCR, lalu verifikasi visual."),
        }

    def plan(self, app: str, goal: str) -> dict:
        route = self.best_route(app, goal)
        if route is None:
            return {
                "ok": True, "app": str(app), "goal": str(goal),
                "source": "fallback", "steps": [],
                "fallback": self.fallback_step(goal),
                "note": "Belum ada jalur berhasil tercatat. Pakai fallback OCR.",
            }
        return {
            "ok": True, "app": str(app), "goal": str(goal),
            "source": "remembered",
            "steps": route.get("steps") or [],
            "detection": route.get("detection") or "",
            "success_count": route.get("success_count") or 0,
            "failure_count": route.get("failure_count") or 0,
            "best_duration_ms": route.get("best_duration_ms"),
            "fallback": self.fallback_step(goal),
            "note": ("Pakai jalur tercepat dulu. Bila elemen berubah, "
                     "catat kegagalan lalu pakai fallback OCR."),
        }
