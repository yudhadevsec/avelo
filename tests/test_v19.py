import pytest

import agent
import avelo_mcp
import task_engine


class FakeUser32:
    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at
        self.moves = 0

    def SetCursorPos(self, x, y):
        self.moves += 1
        if self.fail_at is not None and self.moves == self.fail_at:
            raise RuntimeError("cursor gagal")
        self.calls.append(("move", x, y))

    def mouse_event(self, flags, x, y, data, extra):
        self.calls.append(("event", flags))


def test_drag_path_validation():
    spec = agent.validate_drag_path(
        {"points": [[10, 10], [10, 50], [90, 50]],
         "duration_ms": 300, "hold_start_ms": 10, "hold_end_ms": 20, "steps": 12},
        screen={"width": 100, "height": 100})
    assert spec["points"] == [[10, 10], [10, 50], [90, 50]]
    assert spec["steps"] == 12
    with pytest.raises(ValueError):
        agent.validate_drag_path({"points": [[1, 1]]})
    with pytest.raises(ValueError):
        agent.validate_drag_path({"points": [[0, 0]] * 13})
    with pytest.raises(ValueError):
        agent.validate_drag_path({"points": [[0, 0], [200, 0]]},
                                 screen={"width": 100, "height": 100})
    with pytest.raises(ValueError):
        agent.validate_drag_path({"points": [[0, 0], [1, 1]], "duration_ms": 999999})
    with pytest.raises(ValueError):
        agent.validate_batch_actions([{"type": "drag_path", "points": [[0, 0]]}])


def test_drag_path_moves_through_waypoints_and_releases():
    fake = FakeUser32()
    result = agent.do_drag_path(
        {"points": [[0, 0], [0, 40], [40, 40]],
         "duration_ms": 0, "hold_start_ms": 0, "hold_end_ms": 0, "steps": 8},
        user32=fake, sleep=lambda seconds: None)
    assert result["ok"] is True
    assert result["from"] == [0, 0]
    assert result["to"] == [40, 40]
    moves = [call[1:] for call in fake.calls if call[0] == "move"]
    assert (0, 40) in moves
    events = [call[1] for call in fake.calls if call[0] == "event"]
    assert events == [agent.MOUSEEVENTF_LEFTDOWN, agent.MOUSEEVENTF_LEFTUP]


def test_drag_path_releases_button_on_error():
    fake = FakeUser32(fail_at=3)
    with pytest.raises(RuntimeError):
        agent.do_drag_path(
            {"points": [[0, 0], [40, 40]],
             "duration_ms": 0, "hold_start_ms": 0, "hold_end_ms": 0, "steps": 8},
            user32=fake, sleep=lambda seconds: None)
    events = [call[1] for call in fake.calls if call[0] == "event"]
    assert events[-1] == agent.MOUSEEVENTF_LEFTUP


def test_region_validation_clamps_and_rejects_empty():
    screen = {"width": 1920, "height": 1080}
    region = agent.validate_region(1800, 1000, 500, 500, screen)
    assert region["x"] == 1800
    assert region["width"] == 120
    assert region["height"] == 80
    assert region["screen_width"] == 1920
    with pytest.raises(ValueError):
        agent.validate_region(2000, 0, 100, 100, screen)
    with pytest.raises(ValueError):
        agent.validate_region(0, 0, 0, 100, screen)
    with pytest.raises(ValueError):
        agent.validate_region(0, None, 100, 100, screen)


def test_batch_metrics_and_retry(monkeypatch):
    calls = {"count": 0}

    def flaky(action):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("sekali gagal")
        return {"ok": True}

    monkeypatch.setattr(agent, "_execute_one_action", flaky)
    result = agent.execute_batch([
        {"type": "mouse", "x": 1, "y": 2, "click": "left", "retries": 1},
        {"type": "wait_ms", "ms": 1},
    ])
    assert result["ok"] is True
    assert result["results"][0]["retries"] == 1
    metrics = result["metrics"]
    assert metrics["by_type"]["mouse"]["count"] == 1
    assert metrics["by_type"]["mouse"]["retries"] == 1
    assert metrics["by_type"]["wait_ms"]["count"] == 1
    assert metrics["total_ms"] >= 0
    assert "wall_ms" in metrics


def test_batch_retry_limit_validation():
    with pytest.raises(ValueError):
        agent.validate_batch_actions(
            [{"type": "mouse", "x": 1, "y": 1, "retries": 3}])


def test_task_items_resume_and_evidence(tmp_path):
    store = task_engine.TaskStore(tmp_path / "tasks.json")
    task = store.create_task("Quiz", items=[
        {"id": "q1", "label": "Soal 1"},
        {"id": "q2", "label": "Soal 2"},
    ])
    with pytest.raises(ValueError):
        store.update_item(task["id"], "q1", "done")
    store.update_item(task["id"], "q1", "done", evidence="screenshot-q1.jpg")
    loaded = store.get_task(task["id"])
    assert loaded["items_summary"]["remaining"] == 1
    assert loaded["items_summary"]["next_item"]["id"] == "q2"
    # State bertahan setelah store dibuka ulang, seperti sesi putus.
    reopened = task_engine.TaskStore(tmp_path / "tasks.json")
    assert reopened.get_task(task["id"])["items"][0]["status"] == "done"
    store.verify_task(task["id"], True, "bukti akhir")
    with pytest.raises(ValueError):
        store.complete_task(task["id"])
    store.update_item(task["id"], "q2", "skipped")
    done = store.complete_task(task["id"])
    assert done["status"] == "done"


def test_task_metrics_merge_and_report(tmp_path):
    store = task_engine.TaskStore(tmp_path / "tasks.json")
    task = store.create_task("Benchmark")
    store.record_metrics(task["id"], {
        "total_ms": 100,
        "by_type": {"drag_path": {"count": 2, "ms": 80, "retries": 1, "failed": 0}},
    })
    store.record_metrics(task["id"], {
        "total_ms": 50,
        "by_type": {"drag_path": {"count": 1, "ms": 40, "retries": 0, "failed": 1},
                    "screenshot": {"count": 3, "ms": 10, "retries": 0, "failed": 0}},
    })
    loaded = store.get_task(task["id"])
    assert loaded["metrics"]["total_ms"] == 150
    assert loaded["metrics"]["by_type"]["drag_path"]["count"] == 3
    assert loaded["metrics"]["by_type"]["drag_path"]["retries"] == 1
    report = store.report(task["id"])["markdown"]
    assert "Laporan Task Avelo" in report
    assert "| drag_path | 3 |" in report
    assert "| screenshot | 3 |" in report


class FakeClient:
    def connect(self):
        return {"ok": True, "version": "1.9.1"}

    def screenshot_region(self, quality=70, region=None):
        return b"\xff\xd8jpeg"

    def batch(self, actions, stop_on_error=True, task_id=""):
        return {"ok": True, "metrics": {"total_ms": 1, "by_type": {}}}

    def shell(self, command, timeout=30):
        return {"ok": True, "command_len": len(command)}


def test_mcp_adapter_smoke():
    client = FakeClient()
    init = avelo_mcp.handle_message(
        client, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "avelo"
    tools = avelo_mcp.handle_message(
        client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = [tool["name"] for tool in tools["result"]["tools"]]
    assert "avelo_status" in names
    assert "avelo_batch" in names
    assert "avelo_shell" in names
    shot = avelo_mcp.handle_message(client, {
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "avelo_screenshot", "arguments": {"quality": 70}},
    })
    assert shot["result"]["content"][0]["type"] == "image"
    bad = avelo_mcp.handle_message(client, {
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "tidak-ada", "arguments": {}},
    })
    assert bad["result"]["isError"] is True


def test_ocr_endpoint_honest_not_available():
    # Sejak v1.9.2 OCR memakai Windows.Media.Ocr. Pesan tidak tersedia
    # tetap jujur dan tidak menebak posisi teks.
    assert "Windows.Media.Ocr" in agent.OCR_NOT_AVAILABLE
    assert "menebak" in agent.OCR_NOT_AVAILABLE
