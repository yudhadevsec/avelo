"""Task queue, policy, approval, watchdog, verifier, dan laporan Avelo.

Modul ini tidak menjalankan aksi laptop sendiri. Executor tetap memakai API
v1.7. Modul ini mencatat tugas, pagar policy, approval, checkpoint,
heartbeat, bukti verifikasi, dan laporan akhir.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import rbac

STATUSES = {"queued", "running", "waiting_approval", "done", "failed", "stopped"}
ITEM_STATUSES = {"pending", "running", "done", "failed", "skipped"}
MAX_TASK_ITEMS = 500
SCOPES = {"read", "file", "shell", "gui", "admin"}
STALE_HEARTBEAT_SECONDS = 60

RED_PATTERNS = [
    r"\bformat\b.*\b(disk|drive|[a-z]:)",
    r"\b(remove|delete|hapus)\b.*\b(vm|virtual machine|snapshot)\b",
    r"\b(rm\s+-rf|remove-item\b.*-recurse.*-force|del\s+/[sq])\b",
    r"\b(send|upload|kirim)\b.*\b(token|password|secret|credential)",
    r"\b(change|reset|ubah)\b.*\b(master token|owner password|akun utama)\b",
    r"\bdiskpart\b.*\bclean\b",
]
YELLOW_PATTERNS = [
    r"\b(restart|reboot|shutdown|stop|start)\b.*\b(vm|service|computer|windows|opnsense|dc)\b",
    r"\b(remove|delete|hapus)\b",
    r"\b(firewall|port forwarding|rotate token|ganti token)\b",
    r"\b(install|uninstall|upgrade)\b",
    r"\b(snapshot|checkpoint|backup)\b.*\b(delete|remove|hapus|revert|restore)\b",
    r"\b(password|credential|token)\b",
]
GREEN_ACTIONS = {
    "status", "health", "inventory", "screenshot", "processes", "services",
    "network.diagnose", "ui.tree", "ui.find", "ui.wait", "files.list",
    "files.download", "task.read", "report.read",
}


def now_iso(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).isoformat()


def redact(text: str) -> str:
    text = re.sub(r"(?i)(bearer\s+)[^\s]+", r"\1[redacted]", str(text))
    text = re.sub(r"(?i)((?:token|password|passwd|secret|api[_-]?key|pin)\s*[:=]\s*)[^\s,;]+",
                  r"\1[redacted]", text)
    return text[:2000]


def classify_action(action) -> dict:
    """Klasifikasi aksi: green jalan, yellow approval, red diblokir."""
    if isinstance(action, dict):
        kind = str(action.get("type") or action.get("action") or "").strip().lower()
        text = " ".join(str(action.get(k) or "") for k in
                        ("type", "action", "command", "detail", "target", "name"))
    else:
        kind = str(action or "").strip().lower()
        text = kind
    lowered = text.lower()
    for pattern in RED_PATTERNS:
        if re.search(pattern, lowered):
            return {"level": "red", "reason": "Aksi destruktif atau sensitif diblokir policy."}
    if kind in GREEN_ACTIONS:
        return {"level": "green", "reason": "Aksi baca atau cek status."}
    for pattern in YELLOW_PATTERNS:
        if re.search(pattern, lowered):
            return {"level": "yellow", "reason": "Aksi berisiko perlu approval pemilik."}
    if kind in {"shell", "mouse", "keyboard", "batch", "files.upload", "apps.launch",
                "processes.kill", "services.control", "ui.click", "ui.set-value", "ui.invoke"}:
        return {"level": "yellow", "reason": "Aksi kontrol perlu approval bila masuk task queue."}
    return {"level": "green", "reason": "Tidak ada pola berisiko yang cocok."}


def normalize_scopes(scopes) -> list[str]:
    if scopes is None:
        return sorted(SCOPES)
    if isinstance(scopes, str):
        scopes = [item.strip() for item in re.split(r"[;,]", scopes)]
    result = [str(item).strip().lower() for item in scopes if str(item).strip()]
    unknown = [item for item in result if item not in SCOPES]
    if unknown:
        raise ValueError("Scope tidak dikenal: %s" % ", ".join(unknown))
    return sorted(set(result))


def has_scope(scopes, required: str) -> bool:
    granted = set(normalize_scopes(scopes))
    return required in granted or "admin" in granted


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_pin(pin: str, salt: Optional[str] = None) -> dict:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 120_000)
    return {"salt": salt, "hash": digest.hex(), "iterations": 120_000}


def verify_pin(pin: str, stored: dict) -> bool:
    if not pin or not stored:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", pin.encode(), bytes.fromhex(str(stored.get("salt") or "")),
        int(stored.get("iterations") or 120_000))
    return hmac.compare_digest(digest.hex(), str(stored.get("hash") or ""))


def load_device_rules(path: Path) -> list[str]:
    """Baca aturan perangkat dari JSON list/object atau teks satu aturan per baris."""
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [redact(str(item)) for item in data if str(item).strip()]
        if isinstance(data, dict):
            rules = data.get("rules") or []
            return [redact(str(item)) for item in rules if str(item).strip()]
    except ValueError:
        pass
    return [redact(line.strip("- ").strip()) for line in raw.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def normalize_items(items) -> list[dict]:
    """Validasi daftar item tugas. Item done wajib punya bukti."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError("items harus list")
    if len(items) > MAX_TASK_ITEMS:
        raise ValueError("items maksimal %d" % MAX_TASK_ITEMS)
    seen = set()
    result = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError("items[%d] harus object" % index)
        item_id = str(item.get("id") or ("item-%d" % (index + 1))).strip()[:100]
        if not item_id:
            raise ValueError("items[%d].id kosong" % index)
        if item_id in seen:
            raise ValueError("items id duplikat: %s" % item_id)
        seen.add(item_id)
        status = str(item.get("status") or "pending").strip().lower()
        if status not in ITEM_STATUSES:
            raise ValueError("items[%d].status tidak dikenal: %s" % (index, status))
        evidence = redact(str(item.get("evidence") or ""))
        if status == "done" and not evidence.strip():
            raise ValueError("items[%d] done wajib punya evidence" % index)
        result.append({
            "id": item_id,
            "label": redact(str(item.get("label") or item_id))[:500],
            "status": status,
            "evidence": evidence,
            "finished_at": item.get("finished_at") if status in {"done", "failed", "skipped"} else None,
            "retries": max(0, min(2, int(item.get("retries") or 0))),
        })
    return result


def items_summary(items) -> dict:
    """Ringkasan item dan titik lanjut. Item done tidak diulang."""
    items = items or []
    counts = {status: 0 for status in sorted(ITEM_STATUSES)}
    for item in items:
        counts[item.get("status", "pending")] = counts.get(item.get("status", "pending"), 0) + 1
    next_item = None
    for item in items:
        if item.get("status") in {"pending", "running", "failed"}:
            next_item = {"id": item.get("id"), "label": item.get("label"),
                         "status": item.get("status")}
            break
    remaining = counts.get("pending", 0) + counts.get("running", 0) + counts.get("failed", 0)
    return {"total": len(items), "counts": counts, "remaining": remaining,
            "next_item": next_item}


def merge_metrics(existing, incoming) -> dict:
    """Gabung metrik per jenis aksi. Hanya hitungan dan waktu."""
    merged = {"total_ms": 0.0, "by_type": {}}
    for source in (existing or {}, incoming or {}):
        if not isinstance(source, dict):
            continue
        merged["total_ms"] = round(merged["total_ms"] + float(source.get("total_ms") or 0), 1)
        for kind, bucket in (source.get("by_type") or {}).items():
            if not isinstance(bucket, dict):
                continue
            target = merged["by_type"].setdefault(
                str(kind)[:50], {"count": 0, "ms": 0.0, "retries": 0, "failed": 0})
            target["count"] += int(bucket.get("count") or 0)
            target["ms"] = round(target["ms"] + float(bucket.get("ms") or 0), 1)
            target["retries"] += int(bucket.get("retries") or 0)
            target["failed"] += int(bucket.get("failed") or 0)
    return merged


class TaskStore:
    def __init__(self, path: Path, rules_path: Optional[Path] = None,
                 recovery_hook: Optional[Callable[[dict, str], dict]] = None,
                 permission_store=None):
        self.path = Path(path)
        self.rules_path = Path(rules_path) if rules_path else None
        self.recovery_hook = recovery_hook
        # Tanpa store eksplisit, mode balanced bawaan tanpa grant.
        self.permissions = permission_store or rbac.PermissionStore(
            self.path.parent / "permissions.json")
        self.lock = threading.Lock()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("tasks", [])
                data.setdefault("approvals", [])
                data.setdefault("approval_pin", None)
                return data
        except (OSError, ValueError):
            pass
        return {"tasks": [], "approvals": [], "approval_pin": None}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if os.name != "nt":
            try:
                tmp.chmod(0o600)
            except OSError:
                pass
        tmp.replace(self.path)

    def rules(self) -> list[str]:
        return load_device_rules(self.rules_path) if self.rules_path else []

    def create_task(self, goal: str, target: str = "", timeout_seconds: int = 3600,
                    completion_condition: str = "", agent: str = "unknown",
                    checkpoint_hook: str = "", recovery_hook: str = "",
                    screenshot_before: str = "", items=None) -> dict:
        if not str(goal).strip():
            raise ValueError("goal wajib diisi")
        if timeout_seconds < 1 or timeout_seconds > 86400:
            raise ValueError("timeout_seconds harus 1 sampai 86400")
        task = {
            "id": "task-" + secrets.token_hex(6),
            "goal": redact(goal),
            "target": redact(target),
            "agent": str(agent or "unknown")[:80],
            "status": "queued",
            "timeout_seconds": int(timeout_seconds),
            "completion_condition": redact(completion_condition),
            "checkpoint_hook": redact(checkpoint_hook),
            "recovery_hook": redact(recovery_hook),
            "device_rules": self.rules(),
            "created_at": now_iso(),
            "started_at": None,
            "finished_at": None,
            "active_step": "",
            "step_started_at": None,
            "step_timeout_seconds": None,
            "last_heartbeat_at": None,
            "last_heartbeat_ts": None,
            "last_error": "",
            "screenshot_before": redact(screenshot_before),
            "screenshot_after": "",
            "last_screenshot": redact(screenshot_before),
            "steps": [],
            "successes": [],
            "failures": [],
            "checkpoints": [],
            "verification": None,
            "recovery_attempts": 0,
            "remaining_risk": "",
            "next_step": "",
            "items": normalize_items(items),
            "metrics": {"total_ms": 0.0, "by_type": {}},
        }
        with self.lock:
            data = self._read()
            data["tasks"].append(task)
            self._write(data)
        return task

    def list_tasks(self, status: str = "") -> list[dict]:
        with self.lock:
            tasks = list(self._read()["tasks"])
        if status:
            tasks = [task for task in tasks if task.get("status") == status]
        return tasks

    def get_task(self, task_id: str) -> dict:
        with self.lock:
            for task in self._read()["tasks"]:
                if task.get("id") == task_id:
                    task.setdefault("items", [])
                    task.setdefault("metrics", {"total_ms": 0.0, "by_type": {}})
                    task["items_summary"] = items_summary(task["items"])
                    return task
        raise KeyError("Task tidak ditemukan")

    def _update(self, task_id: str, mutator: Callable[[dict], None]) -> dict:
        with self.lock:
            data = self._read()
            for task in data["tasks"]:
                if task.get("id") == task_id:
                    mutator(task)
                    self._write(data)
                    return task
        raise KeyError("Task tidak ditemukan")

    def start_task(self, task_id: str) -> dict:
        def mutate(task):
            if task["status"] not in {"queued", "waiting_approval"}:
                raise ValueError("Task hanya bisa start dari queued atau waiting_approval")
            now = time.time()
            task["status"] = "running"
            task["started_at"] = task.get("started_at") or now_iso(now)
            task["last_heartbeat_at"] = now_iso(now)
            task["last_heartbeat_ts"] = now
        return self._update(task_id, mutate)

    def heartbeat(self, task_id: str, active_step: str = "", last_error: str = "",
                  screenshot: str = "", step_timeout_seconds: Optional[int] = None) -> dict:
        def mutate(task):
            if task["status"] in {"done", "failed", "stopped"}:
                raise ValueError("Task sudah selesai")
            now = time.time()
            if active_step and active_step != task.get("active_step"):
                task["active_step"] = redact(active_step)
                task["step_started_at"] = now_iso(now)
                task["step_started_ts"] = now
                task["steps"].append({"step": redact(active_step), "at": now_iso(now)})
            if step_timeout_seconds is not None:
                task["step_timeout_seconds"] = int(step_timeout_seconds)
            if last_error:
                task["last_error"] = redact(last_error)
            if screenshot:
                task["last_screenshot"] = redact(screenshot)
            task["last_heartbeat_at"] = now_iso(now)
            task["last_heartbeat_ts"] = now
            if task["status"] == "queued":
                task["status"] = "running"
                task["started_at"] = task.get("started_at") or now_iso(now)
        return self._update(task_id, mutate)

    def add_success(self, task_id: str, title: str, evidence: str = "") -> dict:
        return self._update(task_id, lambda task: task["successes"].append(
            {"title": redact(title), "evidence": redact(evidence), "at": now_iso()}))

    def add_failure(self, task_id: str, title: str, cause: str = "") -> dict:
        def mutate(task):
            task["failures"].append({"title": redact(title), "cause": redact(cause), "at": now_iso()})
            task["last_error"] = redact(cause or title)
        return self._update(task_id, mutate)

    def add_checkpoint(self, task_id: str, name: str, kind: str = "manual",
                       detail: str = "", ok: bool = True) -> dict:
        checkpoint = {"name": redact(name), "kind": redact(kind), "detail": redact(detail),
                      "ok": bool(ok), "at": now_iso()}
        return self._update(task_id, lambda task: task["checkpoints"].append(checkpoint))

    def request_approval(self, task_id: str, action, requested_by: str,
                         expires_in_seconds: int = 900, return_token: bool = False,
                         role: str = "operator") -> dict:
        policy = classify_action(action)
        role = rbac.normalize_role(role)
        kind = rbac.action_type(action)
        verdict = self.permissions.evaluate(policy["level"], role, kind)
        policy = {**policy, "mode": verdict["mode"], "role": role,
                  "action_type": kind}
        if verdict["decision"] == "blocked":
            raise PermissionError(verdict["reason"])
        if verdict["decision"] == "allow":
            if (verdict.get("grant") or {}).get("scope") == "once":
                self.permissions.consume_once(role, kind)
            return {"ok": True, "approval_required": False, "policy": policy,
                    "mode": verdict["mode"], "role": role, "action_type": kind,
                    "auto_approved": bool(verdict.get("grant")),
                    "grant": verdict.get("grant"), "reason": verdict["reason"]}
        if expires_in_seconds < 30 or expires_in_seconds > 86400:
            raise ValueError("expires_in_seconds harus 30 sampai 86400")
        task = self.get_task(task_id) if task_id else {"agent": requested_by}
        approval_token = secrets.token_urlsafe(32)
        approval = {
            "id": "approval-" + secrets.token_hex(6),
            "task_id": task_id,
            "action": redact(json.dumps(action, ensure_ascii=False) if isinstance(action, dict) else str(action)),
            "policy": policy,
            "requested_by": str(requested_by or task.get("agent") or "unknown")[:80],
            "role": role,
            "action_type": kind,
            "mode": verdict["mode"],
            "task_goal": redact(task.get("goal") or "") if task_id else "",
            "status": "pending",
            "created_at": now_iso(),
            "expires_at_ts": time.time() + expires_in_seconds,
            "expires_at": now_iso(time.time() + expires_in_seconds),
            "token_hash": hash_secret(approval_token),
            "pin": None,
            "decided_by": "",
            "decided_at": None,
        }
        with self.lock:
            data = self._read()
            data["approvals"].append(approval)
            for item in data["tasks"]:
                if item.get("id") == task_id:
                    item["status"] = "waiting_approval"
                    item["active_step"] = "Menunggu approval: " + approval["action"][:160]
            self._write(data)
        result = dict(approval)
        result.pop("token_hash", None)
        result.pop("pin", None)
        result["approval_token"] = approval_token if return_token else None
        result["approval_required"] = True
        return result

    def decide_approval(self, approval_id: str, approval_token: str, approved: bool = None,
                        decided_by: str = "Owner", pin: str = "",
                        decision: str = "") -> dict:
        decision = rbac.normalize_decision(decision, approved)
        approved = decision != "deny"
        with self.lock:
            data = self._read()
            for approval in data["approvals"]:
                if approval.get("id") != approval_id:
                    continue
                if approval.get("status") != "pending":
                    raise ValueError("Approval sudah diputuskan")
                if float(approval.get("expires_at_ts") or 0) < time.time():
                    approval["status"] = "expired"
                    self._write(data)
                    raise PermissionError("Approval kedaluwarsa")
                if not approval_token or not hmac.compare_digest(
                        hash_secret(approval_token), str(approval.get("token_hash") or "")):
                    raise PermissionError("Approval token tidak valid")
                if str(decided_by or "").strip().lower() == str(approval.get("requested_by") or "").strip().lower():
                    raise PermissionError("Agent tidak boleh approve tugasnya sendiri")
                stored_pin = approval.get("pin") or data.get("approval_pin")
                if stored_pin and not verify_pin(pin, stored_pin):
                    raise PermissionError("PIN approval tidak valid")
                mode = self.permissions.mode()
                if decision in {"always_allow", "always_allow_forever"} and mode == "strict":
                    raise PermissionError(
                        "Mode strict tidak menyediakan always allow. "
                        "Pilih allow once atau deny.")
                grant = None
                if decision == "allow_once" and not approval.get("task_id"):
                    # Approval mandiri dari aksi langsung: grant sekali
                    # dipakai saat aksi dicoba lagi. Approval tugas
                    # dikonsumsi keputusan itu sendiri.
                    grant = self.permissions.grant_once(
                        approval.get("role") or "operator",
                        approval.get("action_type") or approval.get("action") or "")
                elif decision == "always_allow":
                    grant = self.permissions.grant_session(
                        approval.get("role") or "operator",
                        approval.get("action_type") or approval.get("action") or "")
                elif decision == "always_allow_forever":
                    grant = self.permissions.grant_forever(
                        approval.get("role") or "operator",
                        approval.get("action_type") or approval.get("action") or "",
                        granted_by=str(decided_by or "Owner"))
                approval["status"] = "approved" if approved else "rejected"
                approval["decision"] = decision
                approval["grant"] = grant
                approval["decided_by"] = str(decided_by or "owner")[:80]
                approval["decided_at"] = now_iso()
                for task in data["tasks"]:
                    if task.get("id") == approval.get("task_id"):
                        task["status"] = "running" if approved else "stopped"
                        if not approved:
                            task["finished_at"] = now_iso()
                            task["failures"].append({
                                "title": "Approval ditolak", "cause": approval["action"], "at": now_iso()})
                self._write(data)
                result = dict(approval)
                result.pop("token_hash", None)
                result.pop("pin", None)
                return result
        raise KeyError("Approval tidak ditemukan")

    def set_approval_pin(self, pin: str) -> dict:
        if len(str(pin)) < 4:
            raise ValueError("PIN minimal 4 karakter")
        with self.lock:
            data = self._read()
            data["approval_pin"] = hash_pin(str(pin))
            self._write(data)
        return {"ok": True, "pin_set": True}

    def rotate_approval_token(self, approval_id: str) -> dict:
        token = secrets.token_urlsafe(32)
        with self.lock:
            data = self._read()
            for approval in data["approvals"]:
                if approval.get("id") == approval_id:
                    if approval.get("status") != "pending":
                        raise ValueError("Approval sudah diputuskan")
                    approval["token_hash"] = hash_secret(token)
                    self._write(data)
                    return {"ok": True, "approval_id": approval_id, "approval_token": token}
        raise KeyError("Approval tidak ditemukan")

    def pending_approvals(self) -> list[dict]:
        """Approval menunggu keputusan, untuk menu CMD pemilik."""
        now = time.time()
        result = []
        for approval in self.list_approvals():
            if approval.get("status") != "pending":
                continue
            remaining = int(float(approval.get("expires_at_ts") or 0) - now)
            approval["remaining_seconds"] = max(0, remaining)
            approval["expired"] = remaining <= 0
            approval.setdefault("role", "operator")
            approval.setdefault("action_type", rbac.action_type(approval.get("action") or ""))
            result.append(approval)
        return result

    def list_approvals(self, task_id: str = "") -> list[dict]:
        with self.lock:
            approvals = list(self._read()["approvals"])
        result = []
        for approval in approvals:
            if task_id and approval.get("task_id") != task_id:
                continue
            item = dict(approval)
            item.pop("token_hash", None)
            item.pop("pin", None)
            result.append(item)
        return result

    def verify_task(self, task_id: str, passed: bool, evidence: str, method: str = "") -> dict:
        if passed and not str(evidence).strip():
            raise ValueError("Verifikasi lulus wajib punya evidence")
        verification = {"passed": bool(passed), "evidence": redact(evidence),
                        "method": redact(method), "at": now_iso()}
        return self._update(task_id, lambda task: task.__setitem__("verification", verification))

    def complete_task(self, task_id: str, remaining_risk: str = "", next_step: str = "",
                      screenshot_after: str = "") -> dict:
        def mutate(task):
            verification = task.get("verification") or {}
            if not verification.get("passed") or not str(verification.get("evidence") or "").strip():
                raise ValueError("Task tidak bisa done tanpa verifikasi lulus dan evidence")
            summary = items_summary(task.get("items") or [])
            if summary["remaining"]:
                raise ValueError(
                    "Task masih punya %d item belum selesai. Item berikutnya: %s"
                    % (summary["remaining"],
                       (summary["next_item"] or {}).get("id", "-")))
            task["status"] = "done"
            task["finished_at"] = now_iso()
            task["remaining_risk"] = redact(remaining_risk)
            task["next_step"] = redact(next_step)
            if screenshot_after:
                task["screenshot_after"] = redact(screenshot_after)
                task["last_screenshot"] = redact(screenshot_after)
        return self._update(task_id, mutate)

    def finish_task(self, task_id: str, status: str, cause: str = "",
                    remaining_risk: str = "", next_step: str = "",
                    screenshot_after: str = "") -> dict:
        if status not in {"failed", "stopped"}:
            raise ValueError("status harus failed atau stopped")
        def mutate(task):
            task["status"] = status
            task["finished_at"] = now_iso()
            task["remaining_risk"] = redact(remaining_risk)
            task["next_step"] = redact(next_step)
            if cause:
                task["last_error"] = redact(cause)
                task["failures"].append({"title": "Task " + status, "cause": redact(cause), "at": now_iso()})
            if screenshot_after:
                task["screenshot_after"] = redact(screenshot_after)
                task["last_screenshot"] = redact(screenshot_after)
        return self._update(task_id, mutate)

    def set_items(self, task_id: str, items) -> dict:
        normalized = normalize_items(items)
        def mutate(task):
            task["items"] = normalized
            task["items_summary"] = items_summary(normalized)
        return self._update(task_id, mutate)

    def update_item(self, task_id: str, item_id: str, status: str,
                    evidence: str = "") -> dict:
        status = str(status or "").strip().lower()
        if status not in ITEM_STATUSES:
            raise ValueError("status item tidak dikenal: %s" % status)
        if status == "done" and not str(evidence).strip():
            raise ValueError("Item done wajib punya evidence")
        def mutate(task):
            items = task.get("items") or []
            for item in items:
                if item.get("id") == item_id:
                    item["status"] = status
                    if evidence:
                        item["evidence"] = redact(evidence)
                    item["finished_at"] = now_iso() if status in {"done", "failed", "skipped"} else None
                    task["items"] = items
                    task["items_summary"] = items_summary(items)
                    task["last_heartbeat_at"] = now_iso()
                    task["last_heartbeat_ts"] = time.time()
                    return
            raise KeyError("Item tidak ditemukan")
        return self._update(task_id, mutate)

    def record_metrics(self, task_id: str, metrics: dict) -> dict:
        def mutate(task):
            task["metrics"] = merge_metrics(task.get("metrics"), metrics)
        return self._update(task_id, mutate)

    def watchdog_check(self, now: Optional[float] = None) -> list[dict]:
        """Deteksi heartbeat basi, step timeout, dan task timeout.

        Deteksi pertama menjalankan satu recovery hook bila ada, atau mencatat
        satu percobaan recovery. Deteksi berikutnya menghentikan task.
        """
        now = time.time() if now is None else now
        events = []
        with self.lock:
            data = self._read()
            changed = False
            for task in data["tasks"]:
                if task.get("status") not in {"running", "waiting_approval"}:
                    continue
                reason = ""
                heartbeat_ts = task.get("last_heartbeat_ts")
                if heartbeat_ts and now - float(heartbeat_ts) > STALE_HEARTBEAT_SECONDS:
                    reason = "Heartbeat basi lebih dari 60 detik"
                step_ts = task.get("step_started_ts")
                step_timeout = task.get("step_timeout_seconds")
                if not reason and step_ts and step_timeout and now - float(step_ts) > float(step_timeout):
                    reason = "Step timeout: " + str(task.get("active_step") or "")
                started = task.get("started_at")
                if not reason and started:
                    try:
                        started_ts = datetime.fromisoformat(started).timestamp()
                    except ValueError:
                        started_ts = now
                    if now - started_ts > float(task.get("timeout_seconds") or 3600):
                        reason = "Task timeout"
                if not reason:
                    continue
                changed = True
                if int(task.get("recovery_attempts") or 0) < 1:
                    task["recovery_attempts"] = 1
                    result = {"ok": False, "detail": "Tidak ada recovery hook"}
                    if self.recovery_hook:
                        try:
                            result = self.recovery_hook(dict(task), reason) or result
                        except Exception as exc:  # hook tidak boleh menjatuhkan watchdog
                            result = {"ok": False, "detail": redact(str(exc))}
                    task["failures"].append({
                        "title": "Watchdog recovery", "cause": redact(reason + "; " + str(result.get("detail") or "")),
                        "at": now_iso(now)})
                    task["last_error"] = redact(reason)
                    # Beri satu jendela heartbeat setelah recovery.
                    task["last_heartbeat_ts"] = now
                    task["last_heartbeat_at"] = now_iso(now)
                    if task.get("step_started_ts"):
                        task["step_started_ts"] = now
                    events.append({"task_id": task["id"], "event": "recovery_attempted",
                                   "reason": reason, "recovery": result})
                else:
                    task["status"] = "stopped"
                    task["finished_at"] = now_iso(now)
                    task["last_error"] = redact(reason)
                    task["failures"].append({
                        "title": "Watchdog stop", "cause": redact(reason), "at": now_iso(now)})
                    task["next_step"] = task.get("next_step") or "Cek screenshot terakhir dan lanjut manual."
                    events.append({"task_id": task["id"], "event": "stopped", "reason": reason})
            if changed:
                self._write(data)
        return events

    def live_status(self, now: Optional[float] = None) -> dict:
        now = time.time() if now is None else now
        tasks = self.list_tasks()
        active = [task for task in tasks if task.get("status") in {"running", "waiting_approval", "queued"}]
        current = active[0] if active else None
        stale = bool(current and current.get("last_heartbeat_ts")
                     and now - float(current["last_heartbeat_ts"]) > STALE_HEARTBEAT_SECONDS)
        return {
            "active_task": current,
            "queue": [task for task in tasks if task.get("status") == "queued"],
            "counts": {status: sum(1 for task in tasks if task.get("status") == status)
                       for status in sorted(STATUSES)},
            "stale_heartbeat": stale,
            "stale_after_seconds": STALE_HEARTBEAT_SECONDS,
            "device_rules": self.rules(),
        }

    def report(self, task_id: str) -> dict:
        task = self.get_task(task_id)
        lines = [
            "# Laporan Task Avelo " + task["id"],
            "",
            "Status: " + str(task.get("status")),
            "Tujuan: " + str(task.get("goal") or "-"),
            "Target: " + str(task.get("target") or "-"),
            "Agent: " + str(task.get("agent") or "-"),
            "Mulai: " + str(task.get("started_at") or "-"),
            "Selesai: " + str(task.get("finished_at") or "-"),
            "",
            "## Berhasil",
        ]
        if task.get("successes"):
            for item in task["successes"]:
                lines.append("- %s. Bukti: %s" % (item.get("title"), item.get("evidence") or "-"))
        else:
            lines.append("- Belum ada.")
        lines += ["", "## Gagal"]
        if task.get("failures"):
            for item in task["failures"]:
                lines.append("- %s. Penyebab: %s" % (item.get("title"), item.get("cause") or "-"))
        else:
            lines.append("- Tidak ada.")
        lines += ["", "## Checkpoint"]
        if task.get("checkpoints"):
            for item in task["checkpoints"]:
                lines.append("- %s (%s): %s" % (item.get("name"), item.get("kind"), item.get("detail") or "-"))
        else:
            lines.append("- Tidak ada.")
        verification = task.get("verification") or {}
        summary = items_summary(task.get("items") or [])
        lines += ["", "## Item tugas"]
        if task.get("items"):
            for item in task["items"]:
                lines.append("- %s %s: %s. Bukti: %s" % (
                    item.get("id"), item.get("label"), item.get("status"),
                    item.get("evidence") or "-"))
            lines.append("- Sisa: %d dari %d. Berikutnya: %s" % (
                summary["remaining"], summary["total"],
                (summary["next_item"] or {}).get("id", "-")))
        else:
            lines.append("- Tidak ada daftar item.")
        metrics = task.get("metrics") or {}
        lines += ["", "## Metrik aksi",
                  "- Total: %s ms" % metrics.get("total_ms", 0)]
        by_type = metrics.get("by_type") or {}
        if by_type:
            lines.append("")
            lines.append("| Jenis | Jumlah | Waktu ms | Retry | Gagal |")
            lines.append("|---|---:|---:|---:|---:|")
            for kind in sorted(by_type):
                bucket = by_type[kind]
                lines.append("| %s | %d | %s | %d | %d |" % (
                    kind, bucket.get("count", 0), bucket.get("ms", 0),
                    bucket.get("retries", 0), bucket.get("failed", 0)))
        else:
            lines.append("- Belum ada metrik tercatat.")
        lines += [
            "", "## Verifikasi",
            "- Lulus: %s" % ("ya" if verification.get("passed") else "tidak"),
            "- Metode: %s" % (verification.get("method") or "-"),
            "- Bukti: %s" % (verification.get("evidence") or "-"),
            "", "## Screenshot",
            "- Sebelum: %s" % (task.get("screenshot_before") or "-"),
            "- Sesudah: %s" % (task.get("screenshot_after") or task.get("last_screenshot") or "-"),
            "", "## Aturan perangkat",
        ]
        if task.get("device_rules"):
            lines.extend("- " + rule for rule in task["device_rules"])
        else:
            lines.append("- Tidak ada.")
        lines += [
            "", "## Risiko tersisa",
            task.get("remaining_risk") or "-",
            "", "## Langkah berikutnya",
            task.get("next_step") or "-",
            "",
        ]
        return {"task": task, "markdown": "\n".join(lines)}
