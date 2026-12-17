import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("AVELO_CONFIG_DIR", str(ROOT / ".test-config"))
os.environ.setdefault("AVELO_LICENSE_CONFIG",
                      str(ROOT / ".test-license.json"))
os.environ.setdefault("AVELO_LANGUAGE", "id")

import detection
import live_state
import performance
import playbooks


def element(name="Save", x=10):
    return {"name": name, "role": "Button",
            "bounds": {"x": x, "y": 20, "w": 80, "h": 30},
            "source": "uia", "automation_id": "save",
            "window_title": "App", "enabled": True, "visible": True}


def engine_with(targeted=None, async_verify=None):
    clicks = []
    state = {"elements": [element()]}
    engine = live_state.LiveStateEngine(
        uia_provider=lambda depth, count: {
            "window": {"title": "App"},
            "elements": list(state["elements"])},
        frame_provider=lambda: (4, 4, bytes(16)),
        executor=lambda el, action, value: (
            clicks.append((el["name"], action)) or {"ok": True}),
        targeted_revalidator=targeted,
        async_verify=async_verify,
        metrics=performance.LatencyMetrics(),
        sleep=lambda seconds: None,
    )
    return engine, clicks, state


def test_ref_cache_hit_miss_and_expiry():
    now = [100.0]
    cache = performance.RefCache(ttl=3, clock=lambda: now[0])
    item = live_state.normalize_element(element(), 0)
    assert cache.get(item, "App") is None
    cache.put(item, "App", snapshot_id=1)
    assert cache.get(item, "App").fingerprint == item["fingerprint"]
    now[0] += 3.1
    assert cache.get(item, "App") is None
    assert cache.stats()["hits"] == 1
    assert cache.stats()["misses"] == 2


def test_optimistic_cache_still_revalidates_and_stale_no_click():
    calls = []
    def targeted(target):
        calls.append(target["name"])
        moved = element(x=200)
        return {"elements": [moved], "window": {"title": "App"},
                "settled": True, "changed_regions": []}
    engine, clicks, state = engine_with(targeted=targeted)
    snap = engine.snapshot(sources=("uia",))
    # Elemen benar-benar pindah, snapshot penuh juga melihatnya.
    state["elements"] = [element(x=200)]
    engine.tree_cache.invalidate()
    result = engine.act(snap["snapshot_id"], "e1", "click")
    assert calls == ["Save"]
    assert result["ok"] is False
    assert result["error"] == "stale_ref"
    assert clicks == []


def test_targeted_fingerprint_mismatch_falls_back_full():
    # Regresi Windows 17 Des 2026: targeted memberi runtime_id
    # berbeda untuk elemen yang sama. Bukan stale, fallback penuh.
    def targeted(target):
        other = element()
        other["runtime_id"] = "runtime-lain"
        return {"elements": [other], "window": {"title": "App"},
                "settled": True, "changed_regions": []}
    engine, clicks, _state = engine_with(targeted=targeted)
    snap = engine.snapshot(sources=("uia",))
    result = engine.act(snap["snapshot_id"], "e1", "click")
    assert result["ok"] is True
    assert result["performance"]["targeted_revalidate"] is False
    assert clicks == [("Save", "click")]


def test_optimistic_targeted_hit_clicks_after_match():
    engine, clicks, _state = engine_with(
        targeted=lambda target: {
            "elements": [element()], "window": {"title": "App"},
            "settled": True, "changed_regions": []})
    snap = engine.snapshot(sources=("uia",))
    result = engine.act(snap["snapshot_id"], "e1", "click")
    assert result["ok"] is True
    assert result["performance"]["cache_hit"] is True
    assert result["performance"]["targeted_revalidate"] is True
    assert result["performance"]["revalidated"] is True
    assert clicks == [("Save", "click")]


def test_async_verify_failure_invalidates_cache():
    engine, clicks, _state = engine_with(
        targeted=lambda target: {
            "elements": [element()], "window": {"title": "App"},
            "settled": True, "changed_regions": []},
        async_verify=lambda el, result: False)
    snap = engine.snapshot(sources=("uia",))
    result = engine.act(snap["snapshot_id"], "e1", "click")
    assert result["performance"]["verify_mode"] == "async"
    assert engine.flush_async_verify(timeout=2)
    assert engine.last_async_verify["passed"] is False
    assert engine.ref_cache.stats()["size"] == 0
    assert clicks == [("Save", "click")]


def test_adaptive_settle_static_and_changing():
    static = performance.adaptive_settle(
        lambda: b"same", timeout_ms=500, min_wait_ms=0,
        poll_ms=1, sleep=lambda seconds: None)
    assert static["settled"] is True
    assert static["attempts"] == 2

    frames = iter([b"a", b"b", b"c", b"c", b"c"])
    changing = performance.adaptive_settle(
        lambda: next(frames), timeout_ms=500, min_wait_ms=0,
        poll_ms=1, sleep=lambda seconds: None)
    assert changing["settled"] is True
    assert changing["attempts"] >= 4

    tick = [0.0]
    def clock():
        tick[0] += 0.2
        return tick[0]
    timeout = performance.adaptive_settle(
        lambda: os.urandom(4), timeout_ms=300, min_wait_ms=0,
        poll_ms=1, sleep=lambda seconds: None, clock=clock)
    assert timeout["ok"] is False
    assert timeout["error"] == "not_settled"


def test_parallel_detect_priority_and_cancellation():
    def slow():
        time.sleep(0.25)
        return {"matches": [{"name": "CDP", "center": {"x": 1, "y": 1}}]}
    def fast():
        return {"matches": [{"name": "UI", "center": {"x": 2, "y": 2}}]}
    result = detection.parallel_layered_find(
        "Save", layers=["cdp", "ui_tree"],
        cdp_provider=slow, ui_provider=fast, timeout_ms=50)
    # CDP presisi lebih tinggi dan timeout: hasil UI tidak dipakai.
    assert result["ok"] is False
    assert result["timeout"] is True
    assert result["cancel_requested"] == ["cdp"]

    result = detection.parallel_layered_find(
        "Save", layers=["cdp", "ui_tree"],
        cdp_provider=lambda: {"active": False, "matches": []},
        ui_provider=fast, timeout_ms=500)
    assert result["ok"] is True
    assert result["path"] == "ui_tree"
    assert result["parallel"] is True


def test_tree_cache_reuse_and_refresh():
    calls = []
    def provider(depth, count):
        calls.append(1)
        return {"window": {"title": "App"}, "elements": [element()]}
    engine = live_state.LiveStateEngine(
        uia_provider=provider,
        frame_provider=lambda: (4, 4, bytes(16)),
        metrics=performance.LatencyMetrics(),
        sleep=lambda seconds: None)
    engine.snapshot(sources=("uia",))
    engine.snapshot(sources=("uia",))
    assert len(calls) == 1
    assert engine.tree_cache.stats()["hits"] == 1
    engine.snapshot(sources=("uia",), refresh=True)
    assert len(calls) == 2


def test_async_audit_flush_and_full_queue_fallback(tmp_path):
    path = tmp_path / "audit.jsonl"
    writer = performance.AsyncAuditWriter(path, max_queue=10)
    for index in range(20):
        writer.write({"index": index})
    assert writer.flush(timeout=5)
    writer.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["index"] for line in lines] == list(range(20))

    gate = threading.Event()
    written = []
    def slow_writer(entry):
        gate.wait(timeout=2)
        written.append(entry["index"])
    writer = performance.AsyncAuditWriter(
        tmp_path / "unused.jsonl", max_queue=1, writer=slow_writer)
    writer.write({"index": 1})
    time.sleep(0.05)
    writer.write({"index": 2})
    # Queue penuh: entri ketiga menunggu ruang supaya urutan
    # audit tidak dilompati, tidak dibuang.
    threading.Timer(0.1, gate.set).start()
    assert writer.write({"index": 3}) is True
    assert writer.flush(timeout=5)
    writer.close()
    assert written == [1, 2, 3]


def test_gate_cache_only_parse_and_permission_not_cached(tmp_path,
                                                         monkeypatch):
    import agent
    clients = tmp_path / "clients.json"
    clients.write_text(json.dumps({"clients": [{
        "id": "c1", "name": "Client", "role": "operator",
        "scopes": ["read", "gui"], "disabled": False,
        "token_hash": "0" * 64,
    }]}), encoding="utf-8")
    monkeypatch.setattr(agent, "CLIENTS_FILE", clients)
    monkeypatch.setattr(agent, "_CLIENTS_CACHE",
                        {"signature": None, "clients": []})
    first = agent._clients_cached()
    assert first[0]["disabled"] is False
    data = json.loads(clients.read_text(encoding="utf-8"))
    data["clients"][0]["disabled"] = True
    clients.write_text(json.dumps(data), encoding="utf-8")
    os.utime(clients, None)
    second = agent._clients_cached()
    assert second[0]["disabled"] is True


def test_metrics_and_playbook_fast_lane():
    metrics = performance.LatencyMetrics()
    for value in (10, 20, 30, 100):
        metrics.record("action", value)
    summary = metrics.summary()["action"]
    assert summary["count"] == 4
    assert summary["p50_ms"] == 30
    assert summary["max_ms"] == 100

    book = {"detection_order": ["direct", "cdp", "ui_tree", "ocr"],
            "tuning": {"fast_lane": True}}
    assert playbooks.detection_layers_for_playbook(
        book, proven_path="ui_tree") == ["ui_tree"]
    assert playbooks.detection_layers_for_playbook(
        book, proven_path="ocr") == book["detection_order"]


def test_version_and_flags(monkeypatch):
    import agent
    import agentctl
    assert agent.VERSION == "1.9.7"
    assert agentctl.VERSION == "1.9.7"
    monkeypatch.setenv("AVELO_OPTIMISTIC", "0")
    assert performance.flags()["optimistic"] is False


def test_counters_targeted_vs_full_and_cache():
    performance.COUNTERS.clear()
    engine, clicks, _state = engine_with(
        targeted=lambda target: {
            "elements": [element()], "window": {"title": "App"},
            "settled": True, "changed_regions": []})
    snap = engine.snapshot(sources=("uia",))
    assert engine.act(snap["snapshot_id"], "e1", "click")["ok"]
    counters = performance.COUNTERS.summary()
    assert counters["targeted_revalidate_success"] == 1
    assert counters["cache_hit"] == 1
    assert counters["full_detect"] == 0
    stats = engine.performance_stats()
    assert stats["counters"]["targeted_revalidate_success"] == 1
    assert stats["ref_cache"]["hits"] >= 1

    performance.COUNTERS.clear()
    engine, clicks, _state = engine_with(targeted=None)
    snap = engine.snapshot(sources=("uia",))
    # Tanpa targeted revalidator, cache hit jatuh ke full detect.
    assert engine.act(snap["snapshot_id"], "e1", "click")["ok"]
    counters = performance.COUNTERS.summary()
    assert counters["full_detect"] == 1
    assert counters["targeted_revalidate_failed"] == 1


def test_latency_summary_median_average_p95():
    metrics = performance.LatencyMetrics()
    for value in range(1, 101):
        metrics.record("total", value)
    summary = metrics.summary()["total"]
    assert summary["count"] == 100
    assert summary["avg_ms"] == 50.5
    assert summary["median_ms"] == summary["p50_ms"] == 51
    assert summary["p95_ms"] == 95
    assert summary["max_ms"] == 100


def test_ocr_timeout_config_and_fallback(monkeypatch):
    monkeypatch.delenv("AVELO_OCR_TIMEOUT_MS", raising=False)
    assert performance.ocr_timeout_ms() == 6000
    monkeypatch.setenv("AVELO_OCR_TIMEOUT_MS", "200")
    assert performance.ocr_timeout_ms() == 1000
    monkeypatch.setenv("AVELO_OCR_TIMEOUT_MS", "99999")
    assert performance.ocr_timeout_ms() == 30000
    monkeypatch.setenv("AVELO_OCR_TIMEOUT_MS", "0")
    assert performance.ocr_timeout_ms() == 0
    monkeypatch.setenv("AVELO_OCR_TIMEOUT_MS", "rusak")
    assert performance.ocr_timeout_ms() == 6000

    performance.COUNTERS.clear()
    result, timed_out = performance.run_with_ocr_timeout(
        lambda: time.sleep(0.3) or ["x"], timeout_ms=50)
    assert timed_out is True and result is None
    assert performance.COUNTERS.summary()["ocr_timeout"] == 1
    result, timed_out = performance.run_with_ocr_timeout(
        lambda: ["y"], timeout_ms=1000)
    assert timed_out is False and result == ["y"]
    assert performance.COUNTERS.summary()["ocr_completed"] == 1

    monkeypatch.setenv("AVELO_OCR_TIMEOUT_MS", "1000")
    found = detection.layered_find(
        "Save", layers=["ocr"],
        ocr_provider=lambda: time.sleep(1.2) or {"matches": []})
    assert found["ok"] is False
    assert "ocr_timeout" in found["attempts"][0]["detail"]


def test_targeted_matches_foreground_identity_tiers():
    import ui_automation
    target = {"name": "Seven", "role": "Button",
              "automation_id": "num7Button",
              "runtime_id": "42.1.7", "window_title": "Calculator",
              "bounds": {"x": 364, "y": 498, "w": 96, "h": 63},
              "source": "uia"}
    fresh = {"name": "Seven", "role": "ControlType.Button",
             "automation_id": "num7Button",
             "runtime_id": "42.1.7", "window_title": "Calculator",
             "rect": {"left": 364, "top": 498, "right": 460,
                      "bottom": 561, "width": 96, "height": 63},
             "source": "uia"}
    assert ui_automation.targeted_matches(
        [fresh], target, "Calculator") == [fresh]
    # Runtime berubah, identitas automation+name+role+bounds
    # persis tetap satu kandidat.
    changed = dict(fresh, runtime_id="99.9")
    assert ui_automation.targeted_matches(
        [changed], target, "Calculator") == [changed]
    # Bounds beda bukan kandidat, jendela beda bukan kandidat,
    # sumber win32 bukan kandidat targeted UIA.
    moved = dict(fresh, runtime_id="99.9",
                 rect={"left": 0, "top": 0, "right": 96,
                       "bottom": 63, "width": 96, "height": 63})
    assert ui_automation.targeted_matches(
        [moved], target, "Calculator") == []
    assert ui_automation.targeted_matches(
        [dict(fresh, window_title="Notepad")],
        target, "Calculator") == []
    assert ui_automation.targeted_matches(
        [dict(fresh, source="win32")], target, "Calculator") == []
    # Ambigu dikembalikan utuh, engine yang memutuskan fallback.
    assert len(ui_automation.targeted_matches(
        [fresh, dict(fresh)], target, "Calculator")) == 2
