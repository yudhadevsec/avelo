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
        "warn_always_allow": (
            "Peringatan: Selalu izinkan melewati approval untuk "
            "jenis aksi ini berikutnya. Cabut di Pengaturan Izin."),
        "deny": "Tolak", "local_only": (
            "Halaman ini hanya untuk pemilik dari laptop ini. "
            "Jangan bagikan alamatnya ke internet publik."),
        "tasks": "Tugas aktif", "disabled": "dimatikan",
        "laptops": "Laptop", "this_laptop": "Laptop ini",
        "account": "Account", "security": "Keamanan",
        "agent_state": "Status agent",
        "security_modes": {"strict": "Ketat", "balanced": "Seimbang",
                           "free": "Bebas"},
        "laptops_summary": "%d laptop, %d agent terhubung",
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
        "warn_always_allow": (
            "Warning: Always allow skips approval for this kind "
            "of action next time. Revoke it in Permission Settings."),
        "deny": "Deny", "local_only": (
            "This page is only for the owner on this laptop. "
            "Do not share its address on the public internet."),
        "tasks": "Active tasks", "disabled": "disabled",
        "laptops": "Laptops", "this_laptop": "This laptop",
        "account": "Account", "security": "Security",
        "agent_state": "Agent state",
        "security_modes": {"strict": "Strict", "balanced": "Balanced",
                           "free": "Free"},
        "laptops_summary": "%d laptop, %d agent connected",
        "decision_done": "Decision saved.",
        "decision_failed": "Decision failed. Check the owner token and PIN.",
    },
}

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def is_loopback(client_ip: str) -> bool:
    return str(client_ip or "") in LOOPBACK_HOSTS


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


COLUMN_LABELS = {
    "id": {"name": "Nama", "provider": "Provider", "model": "Model",
           "status": "Status",
           "task": "Tugas", "role": "Akses", "plan": "Plan",
           "version": "Versi", "session_type": "Sesi"},
    "en": {"name": "Name", "provider": "Provider", "model": "Model",
           "status": "Status",
           "task": "Task", "role": "Access", "plan": "Plan",
           "version": "Version", "session_type": "Session"},
}
DEFAULT_COLUMNS = ["name", "provider", "model", "status",
                   "task", "role", "plan"]


def _plan(tier):
    return {"free": "Free Plan", "pro": "Pro Plan",
            "team": "Team Plan"}.get(str(tier or "").lower(), "")


def render_dashboard(data: dict, lang: str = "id",
                     notice: str = "") -> str:
    """Dashboard tabel gelap, kolom dan tema bisa diatur dari profil.

    Referensi tampilan: tabel profil gelap dengan baris rapi,
    status berwarna, dan tombol aksen ungu. Tanpa JavaScript,
    sesuai CSP loopback. Kolom dipilih lewat profil lokal
    `dashboard_columns`, tema lewat `dashboard_theme`.
    """
    text = STRINGS.get(lang, STRINGS["id"])
    labels = COLUMN_LABELS.get(lang, COLUMN_LABELS["id"])
    columns = [c for c in (data.get("columns") or DEFAULT_COLUMNS)
               if c in labels] or list(DEFAULT_COLUMNS)
    theme = "light" if data.get("theme") == "light" else "dark"
    session = data.get("session") or {}
    session_line = ("%s, %s" % (_esc(session.get("agent") or "-"),
                                _esc(session.get("task") or "-"))
                    if session else _esc(text["no_session"]))
    laptops = data.get("laptops") or []
    # Hitungan jujur: laptop adalah laptop, agent adalah agent.
    # Client terhubung bukan laptop kedua.
    laptop_count = sum(1 for item in laptops
                       if item.get("this_laptop")) or (1 if laptops else 0)
    agent_names = set()
    for group in (data.get("team") or [], data.get("agents") or []):
        for item in group:
            if item.get("name") and not item.get("disabled"):
                agent_names.add(str(item["name"]).lower())
    if session.get("agent"):
        agent_names.add(str(session["agent"]).lower())
    for item in laptops:
        if item.get("name") and not item.get("this_laptop") \
                and not item.get("disabled"):
            agent_names.add(str(item["name"]).lower())
    laptops_summary = (text["laptops_summary"]
                       % (laptop_count, len(agent_names))
                       if laptops else text["no_team"])
    # Baris tabel digabung per nama: laptop ini, client, agent
    # aktif, dan sesi aktif saling mengisi kolom yang kosong,
    # jadi provider/model/tugas tidak tampil strip padahal ada.
    rows = []
    by_name = {}

    def merge_row(incoming):
        key = str(incoming.get("name") or "-").lower()
        row = by_name.get(key)
        if row is None:
            by_name[key] = incoming
            rows.append(incoming)
            return
        for field, value in incoming.items():
            if value and not row.get(field):
                row[field] = value
            elif field == "status" and value in ("working", "RUNNING"):
                row[field] = value

    for laptop in laptops:
        merge_row({
            "name": laptop.get("name") or "-",
            "provider": laptop.get("provider") or "",
            "model": laptop.get("model") or "",
            "status": text["disabled"] if laptop.get("disabled")
            else "RUNNING" if laptop.get("this_laptop")
            else laptop.get("status") or "connected",
            "task": text["this_laptop"] if laptop.get("this_laptop")
            else laptop.get("task") or "",
            "role": laptop.get("role_label") or laptop.get("role") or "",
            "plan": _plan(laptop.get("tier")),
            "version": laptop.get("version") or "",
            "session_type": laptop.get("session_type") or "",
            "_plan_text": ("%s: %s" % (text["account"],
                                       _plan(laptop.get("tier")))
                           if laptop.get("tier") else ""),
        })
    for client in data.get("team") or []:
        merge_row({
            "name": client.get("name") or "-",
            "provider": client.get("provider") or "",
            "model": client.get("model") or "",
            "status": text["disabled"] if client.get("disabled")
            else client.get("status") or "connected",
            "task": client.get("task") or "",
            "role": client.get("role_label") or client.get("role") or "",
            "plan": "", "version": "",
            "session_type": client.get("session_type") or "",
            "_plan_text": "",
        })
    for agent_row in data.get("agents") or []:
        merge_row({
            "name": agent_row.get("name") or "-",
            "provider": agent_row.get("provider") or "",
            "model": agent_row.get("model") or "",
            "status": agent_row.get("status") or "working",
            "task": agent_row.get("task") or "",
            "role": "", "plan": "", "version": "",
            "session_type": "", "_plan_text": "",
        })
    if session.get("agent"):
        merge_row({
            "name": session.get("agent") or "-",
            "provider": session.get("provider") or "",
            "model": session.get("model") or "",
            "status": session.get("status") or "working",
            "task": session.get("task") or "",
            "role": "", "plan": "", "version": "",
            "session_type": session.get("session_type") or "",
            "_plan_text": "",
        })
    head_cells = "".join("<th>%s</th>" % _esc(labels[c]) for c in columns)
    body_rows = []
    for row in rows:
        cells = []
        for column in columns:
            value = row.get(column) or "—"
            if column == "status":
                cls = ("off" if value in (text["disabled"], "disabled")
                       else "on")
                cells.append('<td><span class="dot %s"></span>%s</td>'
                             % (cls, _esc(value)))
            elif column == "name":
                extra = ("<small>%s</small>" % _esc(row["_plan_text"])
                         if row.get("_plan_text") else "")
                cells.append("<td><strong>%s</strong>%s</td>"
                             % (_esc(value), extra))
            elif column == "plan" and value != "—":
                cls = ("plan-team" if "Team" in value else
                       "plan-pro" if "Pro" in value else "plan-free")
                cells.append('<td><span class="plan %s">%s</span></td>'
                             % (cls, _esc(value)))
            else:
                cells.append("<td>%s</td>" % _esc(value))
        body_rows.append("<tr>%s</tr>" % "".join(cells))
    table_html = ("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
                  % (head_cells, "".join(body_rows))) if rows else \
        "<p>%s</p>" % _esc(text["no_team"])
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
            '<p class="notice">%s</p>'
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
                _esc(text["warn_always_allow"]),
                _esc(text["approve"]), _esc(text["approve_session"]),
                _esc(text["deny"])))
    requests_html = ("".join(request_blocks) if request_blocks
                     else "<p>%s</p>" % _esc(text["no_requests"]))
    notice_html = ('<p class="notice">%s</p>' % _esc(notice)) if notice else ""
    tasks = data.get("tasks") or {}
    active_tasks = tasks.get("active") or tasks.get("running") or 0
    plan_line = _esc(data.get("plan") or "")
    tier = str(data.get("tier") or "").lower()
    if tier not in ("free", "pro", "team"):
        tier = ("team" if "Team" in plan_line else
                "pro" if "Pro" in plan_line else "free")
    ram = data.get("ram_mb")
    # Label proses: RAM agent beda dari RAM menu di Doctor.
    ram_line = ("RAM %s: %.1f MB" % (data.get("ram_process") or "agent",
                                     ram)) if ram else ""
    plan_chip = ('<span class="chip plan plan-%s">%s</span>'
                 % (tier, plan_line)) if plan_line else ""
    ram_chip = ('<span class="chip">%s</span>' % _esc(ram_line)
                ) if ram_line else ""
    security_mode = str(data.get("security_mode") or "").lower()
    security_label = text["security_modes"].get(security_mode, "")
    # Bebas mencolok merah bold selama filter konten mati.
    security_chip = (
        '<span class="chip security security-%s">%s: '
        '<strong>%s</strong></span>' % (
            security_mode, _esc(text["security"]),
            _esc(security_label))) if security_label else ""
    agent_state = data.get("agent_state") or {}
    state_label = str(agent_state.get("state") or "")
    state_detail = str(agent_state.get("detail") or "")
    state_chip = (
        '<span class="chip">%s: <strong>%s</strong>%s</span>' % (
            _esc(text["agent_state"]), _esc(state_label),
            (" - " + _esc(state_detail)) if state_detail else "")
    ) if state_label else ""
    return """<!DOCTYPE html>
<html lang="%s" data-theme="%s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<style>
:root{--bg:#171a26;--panel:#1f2333;--row:#232839;--line:#31374d;
--text:#e8eaf2;--muted:#9aa1b5;--accent:#a78bfa;--green:#34d399;
--red:#f87171}
html[data-theme="light"]{--bg:#f4f5f9;--panel:#ffffff;--row:#eef0f6;
--line:#d8dce8;--text:#1c1f2a;--muted:#5b6172}
body{font-family:system-ui,sans-serif;margin:0;background:var(--bg);
color:var(--text);line-height:1.5}
main{max-width:72rem;margin:0 auto;padding:1.5rem 1rem 3rem}
h1{font-size:1.4rem;margin:.2rem 0 1rem}
h2{font-size:1.05rem;margin:1.6rem 0 .6rem}
.bar{display:flex;gap:.6rem;flex-wrap:wrap;align-items:center;
margin-bottom:1rem}
.chip{background:var(--panel);border:1px solid var(--line);
border-radius:.6rem;padding:.45rem .8rem;color:var(--muted)}
.chip strong{color:var(--text)}
.plan{font-weight:700}
.plan-free{color:#f87171}
.plan-pro{color:#a78bfa}
.plan-team{color:#fb923c}
.security{font-weight:700}
.security-strict strong{color:#34d399}
.security-balanced strong{color:#fbbf24}
.security-free{border-color:var(--red)}
.security-free strong{color:var(--red)}
table{width:100%%;border-collapse:collapse;background:var(--panel);
border:1px solid var(--line);border-radius:.8rem;overflow:hidden}
th{text-align:left;color:var(--muted);font-weight:600;font-size:.85rem;
padding:.7rem .9rem;border-bottom:1px solid var(--line)}
td{padding:.7rem .9rem;border-bottom:1px solid var(--line)}
tbody tr:nth-child(even){background:var(--row)}
td small{display:block;color:var(--muted)}
.dot{display:inline-block;width:.55rem;height:.55rem;border-radius:50%%;
margin-right:.45rem;background:var(--green)}
.dot.off{background:var(--red)}
.card{background:var(--panel);border:1px solid var(--line);
border-radius:.8rem;padding:1rem;margin:1rem 0}
label{display:block;margin:.6rem 0;color:var(--muted)}
input{width:100%%;padding:.5rem;box-sizing:border-box;background:var(--bg);
color:var(--text);border:1px solid var(--line);border-radius:.5rem}
.row{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.8rem}
button{padding:.55rem .9rem;border-radius:.5rem;border:1px solid var(--line);
background:var(--accent);color:#171a26;font-weight:700;cursor:pointer}
.deny{background:transparent;color:var(--red)}
.notice{border:1px solid var(--line);border-radius:.5rem;padding:.7rem;
color:var(--muted)}
</style>
</head>
<body>
<main>
<h1>%s</h1>
%s
<div class="bar">
<span class="chip">%s <strong>%s</strong></span>
<span class="chip">%s <strong>%s</strong></span>
%s
%s
%s
%s
<span class="chip">%s: <strong>%s</strong></span>
<span class="chip">%s: <strong>%s</strong></span>
</div>
<p class="notice">%s</p>
<h2>%s</h2>
<p>%s</p>
%s
<h2>%s</h2>
%s
</main>
</body>
</html>
""" % (
        _esc(lang), _esc(theme), _esc(text["title"]),
        _esc(text["title"]), notice_html,
        _esc(text["status"]), _esc(data.get("status") or "-"),
        _esc(text["version"]), _esc(data.get("version") or "-"),
        plan_chip, ram_chip, security_chip, state_chip,
        _esc(text["session"]), session_line,
        _esc(text["tasks"]), _esc(active_tasks),
        _esc(text["local_only"]),
        _esc(text["laptops"]), _esc(laptops_summary), table_html,
        _esc(text["requests"]), requests_html)
