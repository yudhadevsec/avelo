"""Client helper Avelo v1.9.6.

Token dibaca dari argumen atau environment AVELO_TOKEN.
AGENT_REMOTE_TOKEN tetap diterima untuk kompatibilitas.
Token tidak pernah di-hardcode di file ini.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request
from typing import Iterator, Optional

import avelo_core
import crypto_hardening


class AgentClient:
    def __init__(self, base_url: str, token: Optional[str] = None,
                 agent_name: str = "Connor", task: str = "Remote GUI",
                 provider: str = "", model: str = "",
                 token_budget: int = 800):
        self.base_url = base_url.rstrip("/")
        self.token = token or os.environ.get("AVELO_TOKEN") or os.environ.get("AGENT_REMOTE_TOKEN", "")
        if not self.token:
            raise ValueError("Token kosong. Isi argumen token atau AVELO_TOKEN.")
        self.agent_name = agent_name
        self.task = task
        self.provider = provider or os.environ.get("AVELO_PROVIDER", "")
        self.model = model or os.environ.get("AVELO_MODEL", "")
        self.token_budget = max(100, min(8000, int(token_budget)))
        self._last_by_path = {}

    def _headers(self, method: str = "GET", path: str = "/",
                 body: bytes = b"") -> dict:
        # Signed HMAC. Token tidak dikirim di kabel.
        headers = crypto_hardening.sign_headers(
            self.token, method, path, body or b"")
        headers.update({
            "X-Agent-Name": self.agent_name,
            "X-Agent-Task": self.task,
            "Content-Type": "application/json",
        })
        return headers

    def request(self, method: str, path: str, body: Optional[dict] = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base_url + path, data=data,
            headers=self._headers(method, path, data or b""),
            method=method)
        try:
            with urllib.request.urlopen(req, timeout=130) as response:
                raw = response.read()
                ctype = response.headers.get_content_type()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            raise RuntimeError(f"HTTP {exc.code}: {raw.decode('utf-8', 'replace')[:1000]}") from exc
        if ctype == "application/json":
            return json.loads(raw.decode())
        return raw

    def connect(self) -> dict:
        """Cek agent hidup dan token valid."""
        return self.request("GET", "/status")

    def claim(self, task: Optional[str] = None) -> dict:
        if task:
            self.task = task
        return self.request("POST", "/session/claim",
                            {"agent": self.agent_name, "task": self.task,
                             "provider": self.provider,
                             "model": self.model})

    def release(self, reason: str = "Selesai") -> dict:
        return self.request("POST", "/session/release",
                            {"agent": self.agent_name, "reason": reason})

    def heartbeat(self, task: Optional[str] = None,
                  activity: Optional[str] = None) -> dict:
        """Heartbeat; task/activity memperbarui popup status agent."""
        body = {"agent": self.agent_name}
        if task:
            self.task = task
            body["task"] = task
        if activity:
            body["activity"] = activity
        return self.request("POST", "/session/heartbeat", body)

    def set_activity(self, activity: str) -> dict:
        """Keterangan singkat dinamis di popup, mis. 'Membuka VMware'."""
        return self.heartbeat(activity=activity)

    def screenshot(self, quality: int = 70) -> bytes:
        return self.request("GET", f"/screenshot?quality={quality}")

    def screenshot_region(self, quality: int = 70,
                          region: Optional[dict] = None) -> bytes:
        params = {"quality": quality}
        if region:
            for key in ("x", "y", "width", "height"):
                if region.get(key) is not None:
                    params[key] = region[key]
        query = urllib.parse.urlencode(params)
        return self.request("GET", f"/screenshot?{query}")

    def batch(self, actions: list[dict], stop_on_error: bool = True,
              task_id: str = "") -> dict:
        body = {"actions": actions, "stop_on_error": stop_on_error}
        if task_id:
            body["task_id"] = task_id
        return self.request("POST", "/actions/batch", body)

    def shell(self, command: str, timeout: int = 30) -> dict:
        return self.request("POST", "/shell",
                            {"command": command, "timeout": timeout})

    def find_text(self, text: str, **kwargs) -> dict:
        kwargs["text"] = text
        return self.request("POST", "/ui/find-text", kwargs)

    def click_text(self, text: str, **kwargs) -> dict:
        kwargs["text"] = text
        return self.request("POST", "/ui/click-text", kwargs)

    def detect_find(self, text: str, **kwargs) -> dict:
        kwargs["text"] = text
        return self.request("POST", "/detect/find", kwargs)

    def detect_click(self, text: str, **kwargs) -> dict:
        kwargs["text"] = text
        return self.request("POST", "/detect/click", kwargs)

    def browser_cdp(self) -> dict:
        return self.request("GET", "/browser/cdp")

    def browser_elements(self, text: str = "", **kwargs) -> dict:
        kwargs["text"] = text or "a"
        return self.request("POST", "/browser/elements", kwargs)

    def screen_hash(self, region: Optional[dict] = None) -> dict:
        return self.request("POST", "/screen/hash", {"region": region})

    def screen_wait_change(self, region: Optional[dict] = None,
                           previous_hash: str = "", timeout_ms: int = 10000,
                           poll_ms: int = 250) -> dict:
        return self.request("POST", "/screen/wait-change", {
            "region": region, "previous_hash": previous_hash,
            "timeout_ms": timeout_ms, "poll_ms": poll_ms})

    def ui_tree(self, max_depth: int = 6, max_elements: int = 500,
                window_title: str = "") -> dict:
        query = urllib.parse.urlencode({
            "max_depth": max_depth, "max_elements": max_elements,
            "window_title": window_title,
        })
        return self.request("GET", f"/ui/tree?{query}")

    def find(self, **query) -> dict:
        return self.request("POST", "/ui/find", query)

    def click_element(self, **query) -> dict:
        return self.request("POST", "/ui/click", query)

    def set_value(self, value: str, **query) -> dict:
        query["value"] = value
        return self.request("POST", "/ui/set-value", query)

    def invoke_element(self, **query) -> dict:
        return self.request("POST", "/ui/invoke", query)

    def wait_ui(self, timeout_ms: int = 10000, poll_ms: int = 250, **condition) -> dict:
        condition["timeout_ms"] = timeout_ms
        condition["poll_ms"] = poll_ms
        return self.request("POST", "/ui/wait", condition)

    def compact(self, data: dict, before: Optional[dict] = None,
                max_tokens: Optional[int] = None) -> dict:
        """Ringkas data untuk context: delta, potong, anggaran token."""
        return avelo_core.compact_response(
            data, max_tokens=max_tokens or self.token_budget,
            before=before)

    def request_compact(self, method: str, path: str,
                        body: Optional[dict] = None,
                        delta: bool = True) -> dict:
        """Request lalu ringkas. Panggilan berikutnya hanya delta."""
        result = self.request(method, path, body)
        if not isinstance(result, dict):
            return {"data": str(result)[:500]}
        before = self._last_by_path.get(path) if delta else None
        self._last_by_path[path] = result
        return self.compact(result, before=before)

    def state(self, since=None, sources="uia", marks=False,
              max_depth=8, max_elements=140) -> dict:
        """Live state: snapshot ringkas atau delta sejak snapshot."""
        params = {"sources": sources, "max_depth": max_depth,
                  "max_elements": max_elements, "marks": marks}
        if since is not None:
            params["since"] = since
        return self.request(
            "GET", "/state?" + urllib.parse.urlencode(params))

    def observe(self, **kwargs) -> dict:
        return self.state(**kwargs)

    def state_act(self, snapshot_id, ref, action, value=None,
                  require_settled=True, verify=None) -> dict:
        body = {"snapshot_id": snapshot_id, "ref": ref,
                "action": action,
                "require_settled": require_settled}
        if value is not None:
            body["value"] = value
        if verify is not None:
            body["verify"] = verify
        return self.request("POST", "/state/act", body)

    def act(self, *args, **kwargs) -> dict:
        return self.state_act(*args, **kwargs)

    def state_wait(self, condition=None, timeout_ms=10000,
                   poll_ms=250, sources="uia") -> dict:
        return self.request("POST", "/state/wait", {
            "condition": condition or {},
            "timeout_ms": timeout_ms, "poll_ms": poll_ms,
            "sources": sources})

    def wait_for(self, *args, **kwargs) -> dict:
        return self.state_wait(*args, **kwargs)

    def agent_state(self) -> dict:
        return self.request("GET", "/agent-state")

    def agents(self) -> dict:
        return self.request("GET", "/agents")

    def doctor(self) -> dict:
        return self.request("GET", "/doctor")

    def marks(self, **query) -> dict:
        return self.request("POST", "/ui/marks", query)

    def guard_scan(self, text: str, source: str = "screen") -> dict:
        return self.request("POST", "/guard/scan",
                            {"text": text, "source": source})

    def job_batch(self, actions: list[dict], label: str = "batch",
                  stop_on_error: bool = True) -> dict:
        return self.request("POST", "/jobs/batch", {
            "actions": actions, "label": label,
            "stop_on_error": stop_on_error})

    def jobs(self) -> dict:
        return self.request("GET", "/jobs")

    def create_task(self, goal: str, **kwargs) -> dict:
        kwargs["goal"] = goal
        return self.request("POST", "/tasks", kwargs)

    def task_heartbeat(self, task_id: str, **kwargs) -> dict:
        return self.request("POST", f"/tasks/{task_id}/heartbeat", kwargs)

    def task_report(self, task_id: str) -> dict:
        return self.request("GET", f"/tasks/{task_id}/report")

    def get_task(self, task_id: str) -> dict:
        return self.request("GET", f"/tasks/{task_id}")

    def set_task_items(self, task_id: str, items: list[dict]) -> dict:
        return self.request("POST", f"/tasks/{task_id}/items", {"items": items})

    def update_task_item(self, task_id: str, item_id: str, status: str,
                         evidence: str = "") -> dict:
        return self.request("POST", f"/tasks/{task_id}/items/{item_id}",
                            {"status": status, "evidence": evidence})

    def live_status(self) -> dict:
        return self.request("GET", "/tasks/live-status")

    def live_frames(self, fps: int = 8, quality: int = 55,
                    max_frames: Optional[int] = None) -> Iterator[tuple[dict, bytes]]:
        """Yield (metadata, jpeg_bytes). Butuh package websockets di client."""
        try:
            from websockets.sync.client import connect as ws_connect
        except ImportError as exc:
            raise RuntimeError("Install package websockets di client untuk live_frames().") from exc
        parsed = urllib.parse.urlparse(self.base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        query = urllib.parse.urlencode({"fps": fps, "quality": quality,
                                        "agent": self.agent_name})
        url = f"{scheme}://{parsed.netloc}/live?{query}"
        headers = self._headers("GET", "/live?" + query, b"")
        headers.pop("Content-Type", None)
        count = 0
        with ws_connect(url, additional_headers=headers) as ws:
            metadata = {}
            for message in ws:
                if isinstance(message, bytes):
                    yield metadata, message
                    count += 1
                    if max_frames is not None and count >= max_frames:
                        return
                else:
                    data = json.loads(message)
                    if data.get("type") == "frame_meta":
                        metadata = data
                    elif data.get("type") == "error":
                        raise RuntimeError(data.get("detail") or "Live error")


def main() -> int:
    parser = argparse.ArgumentParser(description="Client Avelo v1.9.6")
    parser.add_argument("base_url", help="Contoh http://100.x.x.x:8765")
    parser.add_argument("--agent", default="Connor")
    parser.add_argument("--task", default="Remote GUI")
    parser.add_argument("command", choices=["status", "claim", "tree"])
    parser.add_argument("--window-title", default="")
    args = parser.parse_args()
    client = AgentClient(args.base_url, agent_name=args.agent, task=args.task)
    if args.command == "status":
        result = client.connect()
    elif args.command == "claim":
        result = client.claim()
    else:
        result = client.ui_tree(window_title=args.window_title)
    print(json.dumps(result, indent=2, ensure_ascii=False)[:10000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
