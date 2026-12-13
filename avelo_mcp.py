"""MCP adapter Avelo.

Server MCP sederhana lewat stdio. Adapter ini membungkus HTTP API
Avelo yang sudah ada. Dia bukan jalan pintas keamanan: token tetap
wajib, session tetap wajib untuk aksi kontrol, dan scope token tetap
berlaku di agent.

Token dibaca dari environment AVELO_TOKEN, atau AGENT_REMOTE_TOKEN
untuk kompatibilitas. Alamat agent dari AVELO_URL.
Token tidak pernah dicetak ke stdout, stderr, atau log.

Contoh jalan:
    AVELO_URL=http://100.x.x.x:8765 AVELO_TOKEN=... python avelo_mcp.py

Di Windows dengan runtime bawaan:
    set AVELO_URL=http://100.x.x.x:8765
    set AVELO_TOKEN=...
    runtime\\python.exe avelo_mcp.py
"""
from __future__ import annotations

import base64
import json
import os
import sys
from typing import Optional

from connor_client import AgentClient

TOOLS = [
    {
        "name": "avelo_status",
        "description": "Cek status agent Avelo di laptop tujuan.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "avelo_claim",
        "description": "Claim session kontrol. Wajib sebelum batch dan shell.",
        "inputSchema": {
            "type": "object",
            "properties": {"task": {"type": "string"}},
        },
    },
    {
        "name": "avelo_release",
        "description": "Lepas session kontrol.",
        "inputSchema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
        },
    },
    {
        "name": "avelo_screenshot",
        "description": "Ambil screenshot JPEG, layar penuh atau satu wilayah.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "quality": {"type": "integer", "minimum": 10, "maximum": 95},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
        },
    },
    {
        "name": "avelo_batch",
        "description": "Jalankan batch aksi GUI: mouse, drag_path, keyboard, text, keys, wait_ms, wait_ui, click_element.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actions": {"type": "array", "items": {"type": "object"}},
                "stop_on_error": {"type": "boolean"},
                "task_id": {"type": "string"},
            },
            "required": ["actions"],
        },
    },
    {
        "name": "avelo_find_smart",
        "description": "Cari elemen atau teks berurutan: CDP, UI tree, OCR. Hasil melaporkan jalur yang dipakai.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "exact": {"type": "boolean"},
                "occurrence": {"type": "integer", "minimum": 1},
                "layers": {"type": "array", "items": {"type": "string"}},
                "window_title": {"type": "string"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "avelo_click_smart",
        "description": "Klik elemen atau teks lewat lapisan deteksi berurutan. Kandidat ganda ditolak, tidak ditebak.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "exact": {"type": "boolean"},
                "occurrence": {"type": "integer", "minimum": 1},
                "layers": {"type": "array", "items": {"type": "string"}},
                "window_title": {"type": "string"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "avelo_shell",
        "description": "Jalankan perintah PowerShell. Butuh scope shell di token dan session aktif.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "minimum": 1, "maximum": 300},
            },
            "required": ["command"],
        },
    },
]


def make_client() -> AgentClient:
    base_url = os.environ.get("AVELO_URL", "").strip()
    if not base_url:
        raise ValueError("AVELO_URL belum diisi. Contoh http://100.x.x.x:8765")
    token = os.environ.get("AVELO_TOKEN") or os.environ.get("AGENT_REMOTE_TOKEN", "")
    if not token:
        raise ValueError("AVELO_TOKEN belum diisi.")
    return AgentClient(
        base_url,
        token=token,
        agent_name=os.environ.get("AVELO_AGENT_NAME", "Avelo MCP"),
        task=os.environ.get("AVELO_TASK", "MCP"),
    )


def call_tool(client: AgentClient, name: str, arguments: Optional[dict]) -> dict:
    args = arguments or {}
    if name == "avelo_status":
        result = client.connect()
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    if name == "avelo_claim":
        result = client.claim(task=args.get("task"))
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    if name == "avelo_release":
        result = client.release(reason=str(args.get("reason") or "Selesai"))
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    if name == "avelo_screenshot":
        region = None
        if any(key in args for key in ("x", "y", "width", "height")):
            region = {key: args.get(key) for key in ("x", "y", "width", "height")}
        data = client.screenshot_region(
            quality=int(args.get("quality", 70)), region=region)
        return {"content": [{
            "type": "image",
            "data": base64.b64encode(data).decode(),
            "mimeType": "image/jpeg",
        }]}
    if name == "avelo_batch":
        result = client.batch(
            list(args.get("actions") or []),
            stop_on_error=bool(args.get("stop_on_error", True)),
            task_id=str(args.get("task_id") or ""),
        )
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    if name in {"avelo_find_smart", "avelo_click_smart"}:
        kwargs = {k: args[k] for k in
                  ("exact", "occurrence", "layers", "window_title", "region")
                  if k in args}
        method = client.detect_find if name == "avelo_find_smart" else client.detect_click
        result = method(str(args.get("text") or ""), **kwargs)
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    if name == "avelo_shell":
        result = client.shell(
            str(args.get("command") or ""),
            timeout=int(args.get("timeout", 30)),
        )
        return {"content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False)}]}
    raise ValueError("Tool tidak dikenal: %s" % name)


def handle_message(client: AgentClient, message: dict) -> Optional[dict]:
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": params.get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "avelo", "version": "1.9.3"},
        }}
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            result = call_tool(client, str(params.get("name") or ""),
                               params.get("arguments"))
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "isError": True,
                "content": [{"type": "text", "text": str(exc)[:1000]}],
            }}
    if msg_id is None:
        return None
    return {"jsonrpc": "2.0", "id": msg_id, "error": {
        "code": -32601, "message": "Method tidak dikenal: %s" % method}}


def main() -> int:
    try:
        client = make_client()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        response = handle_message(client, message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
