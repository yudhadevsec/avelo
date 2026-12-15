"""Tes bounds dan klik elemen web CDP 1.9.6.

Regresi Windows asli 15 Des 2026: ANTARA News terbaca 100 elemen
tapi semua bounds nol, klik link ditolak 501 no_bounds.
"""
import json

import agent
import browser_cdp
import live_state

METRICS = {
    "screen_x": 100, "screen_y": 50, "outer_width": 1300,
    "outer_height": 900, "inner_width": 1280, "inner_height": 800,
    "device_pixel_ratio": 1.25, "scroll_x": 0, "scroll_y": 600,
    "url": "https://www.antaranews.com/terkini", "title": "Terkini",
}
DETECTED = {"active": True, "browser": "Chrome", "port": 9222,
            "tabs": [{"title": "Terkini",
                      "url": "https://www.antaranews.com/terkini",
                      "websocket_url": "ws://127.0.0.1:9222/x"}]}


def ax_node(backend_id, name, role="link"):
    return {"nodeId": str(backend_id), "backendDOMNodeId": backend_id,
            "role": {"value": role}, "name": {"value": name},
            "properties": []}


class FakeWs:
    """CDP palsu: AX tree, metrics, DOMSnapshot, box model, Input."""

    def __init__(self, nodes, layout_bounds, scroll_y=600):
        self.nodes = nodes
        self.layout_bounds = layout_bounds  # backend_id -> [x,y,w,h] dokumen
        self.scroll_y = scroll_y
        self.calls = []
        self.inputs = []

    def call(self, method, params=None):
        params = params or {}
        self.calls.append((method, params))
        if method == "Accessibility.getFullAXTree":
            return {"nodes": self.nodes}
        if method == "Runtime.evaluate":
            if params.get("expression") == "window.scrollY":
                return {"result": {"value": self.scroll_y}}
            metrics = dict(METRICS, scroll_y=self.scroll_y)
            return {"result": {"value": metrics}}
        if method == "DOMSnapshot.captureSnapshot":
            backend_ids = [n["backendDOMNodeId"] for n in self.nodes]
            indexes, bounds = [], []
            for index, backend_id in enumerate(backend_ids):
                if backend_id in self.layout_bounds:
                    indexes.append(index)
                    bounds.append(self.layout_bounds[backend_id])
            return {"documents": [{
                "nodes": {"backendNodeId": backend_ids},
                "layout": {"nodeIndex": indexes, "bounds": bounds}}]}
        if method == "DOM.getBoxModel":
            rect = self.layout_bounds.get(params["backendNodeId"])
            if not rect:
                raise RuntimeError("No box model")
            x, y, w, h = rect
            y = y - self.scroll_y  # viewport sesudah scrollIntoView
            return {"model": {"content": [
                x, y, x + w, y, x + w, y + h, x, y + h]}}
        if method == "Input.dispatchMouseEvent":
            self.inputs.append(params)
            if params.get("type") == "mouseWheel":
                self.scroll_y += params["deltaY"]
            return {}
        return {}

    def close(self):
        pass


def test_bounds_from_dom_snapshot_and_conversion():
    nodes = [ax_node(7, "Berita utama"), ax_node(8, "Tanpa layout")]
    fake = FakeWs(nodes, {7: [200, 900, 400, 40]})
    result = browser_cdp.accessibility_tree(
        detected=DETECTED, ws_factory=lambda url: fake)
    assert result["bounds_count"] == 1
    # Satu panggilan DOMSnapshot untuk semua node, bukan per elemen.
    methods = [m for m, _ in fake.calls]
    assert methods.count("DOMSnapshot.captureSnapshot") == 1
    node = result["nodes"][0]
    # Dokumen y900 - scroll 600 = viewport y300.
    assert node["viewport_bounds"] == {
        "x": 200, "y": 300, "w": 400, "h": 40}
    # Layar: screen 100,50 + chrome x10, y90 + viewport, kali DPR 1,25.
    assert node["bounds"] == {"x": 388, "y": 550, "w": 500, "h": 50}
    # Node tanpa layout tetap bounds nol jujur.
    assert "bounds" not in result["nodes"][1]

    elements = live_state.cdp_ax_elements(
        result["nodes"], url=METRICS["url"])
    assert elements[0]["bounds"]["w"] == 500
    assert "scroll" in live_state.normalize_element(
        elements[0])["patterns"]


def test_viewport_to_screen_math():
    rect = {"x": 0, "y": 0, "w": 1280, "h": 800}
    screen = browser_cdp.viewport_to_screen(rect, METRICS)
    assert screen == {"x": 138, "y": 175, "w": 1600, "h": 1000}
    doc = browser_cdp.document_to_viewport(
        {"x": 10, "y": 900, "w": 100, "h": 20}, METRICS)
    assert doc == {"x": 10, "y": 300, "w": 100, "h": 20}


def _cdp_engine(fake, executor=None):
    def provider():
        result = browser_cdp.accessibility_tree(
            detected=DETECTED, ws_factory=lambda url: fake)
        return {"elements": live_state.cdp_ax_elements(
            result["nodes"], url=METRICS["url"]),
            "window": {"title": "Terkini", "process": "browser"}}
    return live_state.LiveStateEngine(
        cdp_provider=provider,
        executor=executor or agent._live_executor)


def test_click_cdp_ref_dispatches_input(monkeypatch):
    nodes = [ax_node(7, "Berita utama")]
    fake = FakeWs(nodes, {7: [200, 900, 400, 40]})
    monkeypatch.setattr(
        browser_cdp, "detect_cdp", lambda ports=browser_cdp.DEFAULT_PORTS: DETECTED)
    monkeypatch.setattr(
        browser_cdp, "CdpWebSocket", lambda url, timeout=5.0: fake)
    engine = _cdp_engine(fake)
    snap = engine.snapshot(sources=("cdp",))
    element = snap["elements"][0]
    assert element["bounds"]["w"] > 0
    assert "cdp_viewport" not in element  # internal, payload ringkas
    result = engine.act(snap["snapshot_id"], element["ref"], "click")
    assert result["ok"] is True, result
    assert result["result"]["path"] == "cdp"
    kinds = [i["type"] for i in fake.inputs]
    assert kinds == ["mouseMoved", "mousePressed", "mouseReleased"]
    # Titik tengah viewport: x 200+200, y (900-600)+20.
    assert fake.inputs[1]["x"] == 400 and fake.inputs[1]["y"] == 320


def test_zero_bounds_cdp_never_clicked(monkeypatch):
    nodes = [ax_node(8, "Tanpa layout")]
    fake = FakeWs(nodes, {})
    monkeypatch.setattr(
        browser_cdp, "detect_cdp", lambda ports=browser_cdp.DEFAULT_PORTS: DETECTED)
    monkeypatch.setattr(
        browser_cdp, "CdpWebSocket", lambda url, timeout=5.0: fake)
    engine = _cdp_engine(fake)
    snap = engine.snapshot(sources=("cdp",))
    result = engine.act(
        snap["snapshot_id"], snap["elements"][0]["ref"], "click")
    assert result["ok"] is False
    assert result["error"] == "no_bounds"
    assert fake.inputs == []


def test_stale_cdp_snapshot_zero_clicks(monkeypatch):
    nodes = [ax_node(7, "Berita utama")]
    fake = FakeWs(nodes, {7: [200, 900, 400, 40]})
    monkeypatch.setattr(
        browser_cdp, "detect_cdp", lambda ports=browser_cdp.DEFAULT_PORTS: DETECTED)
    monkeypatch.setattr(
        browser_cdp, "CdpWebSocket", lambda url, timeout=5.0: fake)
    engine = _cdp_engine(fake)
    first = engine.snapshot(sources=("cdp",))
    engine.snapshot(sources=("cdp",))  # snapshot baru, yang lama mati
    result = engine.act(
        first["snapshot_id"], first["elements"][0]["ref"], "click")
    assert result["ok"] is False
    assert result["error"] == "stale_ref"
    assert fake.inputs == []


def test_scroll_action_proves_position_change(monkeypatch):
    nodes = [ax_node(1, "Terkini - ANTARA News", role="RootWebArea")]
    fake = FakeWs(nodes, {1: [0, 0, 1280, 5000]})
    monkeypatch.setattr(
        browser_cdp, "detect_cdp", lambda ports=browser_cdp.DEFAULT_PORTS: DETECTED)
    monkeypatch.setattr(
        browser_cdp, "CdpWebSocket", lambda url, timeout=5.0: fake)
    engine = _cdp_engine(fake)
    snap = engine.snapshot(sources=("cdp",))
    result = engine.act(
        snap["snapshot_id"], snap["elements"][0]["ref"], "scroll",
        value="600")
    assert result["ok"] is True, result
    assert result["result"]["scroll_before"] == 600
    assert result["result"]["scroll_after"] == 1200
    assert fake.inputs[0]["type"] == "mouseWheel"


def test_snapshot_100_elements_payload_bounded():
    nodes = [ax_node(i + 1, "Link berita nomor %d yang cukup panjang" % i)
             for i in range(100)]
    layout = {i + 1: [100, 700 + i * 50, 600, 36] for i in range(100)}
    fake = FakeWs(nodes, layout)
    engine = _cdp_engine(fake)
    snap = engine.snapshot(sources=("cdp",))
    assert snap["count"] == 100
    assert all(e["bounds"]["w"] > 0 for e in snap["elements"])
    payload = len(json.dumps(snap).encode())
    # Benchmark Windows: 23.340 byte tanpa bounds. Bounds nyata
    # tidak boleh meledakkan payload.
    assert payload < 30000, payload
