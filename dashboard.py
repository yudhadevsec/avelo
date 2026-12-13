"""Dashboard lokal pemilik Avelo.

Halaman HTML sederhana dari agent sendiri. Hanya dibuka dari
laptop ini lewat loopback. Keputusan izin tetap butuh token
pemilik yang diketik di form. Token tidak pernah masuk URL,
cookie, atau halaman.
"""
from __future__ import annotations

import html
from typing import Any

STRINGS = {
    "id": {
        "title": "Dashboard Avelo", "status": "Status",
        "version": "Versi", "session": "Sesi", "no_session": "Tidak ada sesi aktif",
        "team": "Tim terhubung", "no_team": "Belum ada yang terhubung",
        "requests": "Permintaan izin", "no_requests": "Tidak ada permintaan izin menunggu",
        "task": "Tugas", "requested": "Yang diminta",
        "requested_by": "Diminta oleh", "time_left": "Sisa waktu",
        "seconds": "detik", "owner_token": "Token pemilik",
        "pin": "PIN bila dipasang", "approve": "Setujui sekali ini",
        "approve_session": "Selalu izinkan selama Avelo jalan",
        "deny": "Tolak", "local_only": (
            "Halaman ini hanya untuk pemilik dari laptop ini. "
            "Jangan bagikan alamatnya ke internet publik."),
        "tasks": "Tugas aktif", "disabled": "dimatikan",
        "decision_done": "Keputusan tersimpan.",
        "decision_failed": "Keputusan gagal. Periksa token pemilik dan PIN.",
    },
    "en": {
        "title": "Avelo Dashboard", "status": "Status",
        "version": "Version", "session": "Session", "no_session": "No active session",
        "team": "Connected team", "no_team": "Nobody connected yet",
        "requests": "Permission requests", "no_requests": "No pending permission requests",
        "task": "Task", "requested": "Requested",
        "requested_by": "Requested by", "time_left": "Time left",
        "seconds": "seconds", "owner_token": "Owner token",
        "pin": "PIN if set", "approve": "Approve this once",
        "approve_session": "Always allow while Avelo runs",
        "deny": "Deny", "local_only": (
            "This page is only for the owner on this laptop. "
            "Do not share its address on the public internet."),
        "tasks": "Active tasks", "disabled": "disabled",
        "decision_done": "Decision saved.",
        "decision_failed": "Decision failed. Check the owner token and PIN.",
    },
}

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def is_loopback(client_ip: str) -> bool:
    return str(client_ip or "") in LOOPBACK_HOSTS


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def render_dashboard(data: dict, lang: str = "id",
                     notice: str = "") -> str:
    text = STRINGS.get(lang, STRINGS["id"])
    session = data.get("session") or {}
    if session:
        session_line = "%s, %s" % (
            _esc(session.get("agent") or "-"),
            _esc(session.get("task") or "-"))
    else:
        session_line = _esc(text["no_session"])
    team_items = []
    for client in data.get("team") or []:
        suffix = ", " + text["disabled"] if client.get("disabled") else ""
        team_items.append("<li>%s, %s%s</li>" % (
            _esc(client.get("name") or "-"),
            _esc(client.get("role_label") or client.get("role") or "-"),
            _esc(suffix)))
    team_html = ("<ul>%s</ul>" % "".join(team_items) if team_items
                 else "<p>%s</p>" % _esc(text["no_team"]))
    request_blocks = []
    for item in data.get("approvals") or []:
        approval_id = _esc(item.get("id") or "")
        request_blocks.append(
            '<section class="card">'
            "<p><strong>%s:</strong> %s</p>"
            "<p><strong>%s:</strong> %s</p>"
            "<p><strong>%s:</strong> %s (%s)</p>"
            "<p><strong>%s:</strong> %s %s</p>"
            '<form method="post" action="/dashboard/approvals/%s/decide">'
            '<label>%s <input type="password" name="token" '
            'autocomplete="off" required></label>'
            '<label>%s <input type="password" name="pin" '
            'autocomplete="off"></label>'
            '<div class="row">'
            '<button name="decision" value="allow_once">%s</button>'
            '<button name="decision" value="always_allow">%s</button>'
            '<button class="deny" name="decision" value="deny">%s</button>'
            "</div></form></section>" % (
                _esc(text["task"]), _esc(item.get("task_goal") or "-"),
                _esc(text["requested"]),
                _esc(str(item.get("action") or "")[:300]),
                _esc(text["requested_by"]),
                _esc(item.get("requested_by") or "-"),
                _esc(item.get("role_label") or item.get("role") or "-"),
                _esc(text["time_left"]),
                _esc(int(item.get("remaining_seconds") or 0)),
                _esc(text["seconds"]), approval_id,
                _esc(text["owner_token"]), _esc(text["pin"]),
                _esc(text["approve"]), _esc(text["approve_session"]),
                _esc(text["deny"])))
    requests_html = ("".join(request_blocks) if request_blocks
                     else "<p>%s</p>" % _esc(text["no_requests"]))
    notice_html = ('<p class="notice">%s</p>' % _esc(notice)) if notice else ""
    tasks = data.get("tasks") or {}
    active_tasks = tasks.get("active") or tasks.get("running") or 0
    return """<!DOCTYPE html>
<html lang="%s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:44rem;
padding:0 1rem;line-height:1.5}
.card{border:1px solid #8884;border-radius:.75rem;padding:1rem;margin:1rem 0}
label{display:block;margin:.6rem 0}
input{width:100%%;padding:.5rem;box-sizing:border-box}
.row{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.8rem}
button{padding:.55rem .9rem;border-radius:.5rem;border:1px solid #8886;
cursor:pointer}
.deny{font-weight:700}
.notice{border:1px solid #8884;border-radius:.5rem;padding:.7rem}
</style>
</head>
<body>
<h1>%s</h1>
%s
<p>%s</p>
<section class="card">
<p><strong>%s:</strong> %s</p>
<p><strong>%s:</strong> %s</p>
<p><strong>%s:</strong> %s</p>
<p><strong>%s:</strong> %s</p>
</section>
<h2>%s</h2>
%s
<h2>%s</h2>
%s
</body>
</html>
""" % (
        _esc(lang), _esc(text["title"]), _esc(text["title"]), notice_html,
        _esc(text["local_only"]),
        _esc(text["status"]), _esc(data.get("status") or "-"),
        _esc(text["version"]), _esc(data.get("version") or "-"),
        _esc(text["session"]), session_line,
        _esc(text["tasks"]), _esc(active_tasks),
        _esc(text["team"]), team_html,
        _esc(text["requests"]), requests_html)
