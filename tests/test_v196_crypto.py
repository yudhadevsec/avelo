"""Tes hardening kripto 1.9.6: signing, DPAPI, integritas."""
import base64
import hashlib
import json
import time

import pytest
from fastapi.testclient import TestClient

import agent
import agentctl
import crypto_hardening
import license_client
from connor_client import AgentClient


class FakeDPAPI:
    """DPAPI palsu: XOR kunci tes, cukup untuk roundtrip."""

    def protect(self, data):
        return bytes(b ^ 0x5A for b in data)

    def unprotect(self, data):
        return bytes(b ^ 0x5A for b in data)


@pytest.fixture(autouse=True)
def clean_crypto(tmp_path, monkeypatch):
    monkeypatch.setenv("AVELO_LICENSE_CONFIG",
                       str(tmp_path / "license.json"))
    monkeypatch.setenv("AVELO_LANGUAGE", "id")
    agent._NONCE_CACHE = crypto_hardening.NonceCache()
    agent.AUTH_LIMITER.clear("testclient")
    agent.AUTH_LIMITER.clear("100.89.93.74")
    yield
    crypto_hardening.set_backend(None)
    agent._INTEGRITY = None


def signed(token, method, path, body=b"", **kwargs):
    return crypto_hardening.sign_headers(
        token, method, path, body, **kwargs)


def test_signed_request_ok_and_token_not_sent():
    client = TestClient(agent.app)
    headers = signed(agent.AGENT_TOKEN, "GET", "/status")
    assert "Authorization" not in headers
    assert agent.AGENT_TOKEN not in json.dumps(headers)
    resp = client.get("/status", headers=headers)
    assert resp.status_code == 200


def test_official_client_headers_have_no_bearer():
    client = AgentClient("http://100.89.93.74:8765",
                         token="token-rahasia-tes")
    headers = client._headers("POST", "/shell", b"{}")
    assert "Authorization" not in headers
    assert "token-rahasia-tes" not in json.dumps(headers)
    assert headers[crypto_hardening.HEADER_SIGNATURE]


def test_signed_body_tamper_rejected():
    client = TestClient(agent.app)
    body = json.dumps({"agent": "Connor", "task": "tes"}).encode()
    headers = signed(agent.AGENT_TOKEN, "POST", "/session/claim", body)
    headers["Content-Type"] = "application/json"
    resp = client.post(
        "/session/claim", headers=headers,
        content=json.dumps({"agent": "Connor",
                            "task": "diubah"}).encode())
    assert resp.status_code == 401
    assert "bad_signature" in resp.text


def test_signed_stale_timestamp_rejected():
    client = TestClient(agent.app)
    headers = signed(agent.AGENT_TOKEN, "GET", "/status",
                     timestamp=int(time.time()) - 3600)
    resp = client.get("/status", headers=headers)
    assert resp.status_code == 401
    assert "stale_timestamp" in resp.text


def test_signed_nonce_replay_rejected():
    client = TestClient(agent.app)
    headers = signed(agent.AGENT_TOKEN, "GET", "/status",
                     nonce="nonce-tes-replay")
    assert client.get("/status", headers=headers).status_code == 200
    resp = client.get("/status", headers=headers)
    assert resp.status_code == 401
    assert "nonce_replay" in resp.text


def test_bearer_non_loopback_rejected_loopback_ok(monkeypatch):
    client = TestClient(agent.app)
    headers = {"Authorization": "Bearer " + agent.AGENT_TOKEN}
    # TestClient loopback pemilik tetap jalan.
    assert client.get("/status", headers=headers).status_code == 200
    monkeypatch.setattr(agent, "_client_ip",
                        lambda request: "100.89.93.74")
    resp = client.get("/status", headers=headers)
    assert resp.status_code == 401
    assert "bearer_not_accepted" in resp.text
    # Signed dari tailnet tetap jalan.
    ok = signed(agent.AGENT_TOKEN, "GET", "/status")
    assert client.get("/status", headers=ok).status_code == 200


def test_legacy_client_record_can_sign(tmp_path, monkeypatch):
    token = "token-client-lama"
    clients = {"clients": [{
        "id": "client-lama", "name": "Connor",
        "token_hash": hashlib.sha256(token.encode()).hexdigest(),
        "role": "owner", "scopes": ["read", "gui"],
        "session_type": "permanent"}]}
    path = tmp_path / "clients.json"
    path.write_text(json.dumps(clients), encoding="utf-8")
    monkeypatch.setattr(agent, "CLIENTS_FILE", path)
    client = TestClient(agent.app)
    resp = client.get("/status",
                      headers=signed(token, "GET", "/status"))
    assert resp.status_code == 200


def test_new_pairing_record_signing_key_encrypted(tmp_path, monkeypatch):
    crypto_hardening.set_backend(FakeDPAPI())
    clients_path = tmp_path / "clients.json"
    pairing_path = tmp_path / "pairing.json"
    monkeypatch.setattr(agent, "CLIENTS_FILE", clients_path)
    monkeypatch.setattr(agent, "PAIRING_FILE", pairing_path)
    client = TestClient(agent.app)
    master = {"Authorization": "Bearer " + agent.AGENT_TOKEN}
    created = client.post("/pair/create", headers=master,
                          json={"role": "operator"})
    assert created.status_code == 200
    redeemed = client.post("/pair/redeem", json={
        "code": created.json()["code"], "client_name": "Connor"})
    assert redeemed.status_code == 200
    token = redeemed.json()["token"]
    record = json.loads(
        clients_path.read_text(encoding="utf-8"))["clients"][0]
    assert record["signing_key_enc"].startswith(
        crypto_hardening.ENVELOPE_PREFIX)
    assert token not in clients_path.read_text(encoding="utf-8")
    # Hash tersimpan bukan kunci signing.
    assert record["token_hash"] != hashlib.sha256(
        token.encode()).hexdigest()
    resp = client.get("/status",
                      headers=signed(token, "GET", "/status"))
    assert resp.status_code == 200


def test_dpapi_roundtrip_and_migration(tmp_path):
    crypto_hardening.set_backend(FakeDPAPI())
    path = tmp_path / "license.json"
    secret = {"license_key": "AVELO-XXXX-XXXX-XXXX",
              "token": "jwt-rahasia"}
    path.write_text(json.dumps(secret), encoding="utf-8")
    loaded = crypto_hardening.read_secret_json(path)
    assert loaded == secret
    stored = path.read_text(encoding="utf-8")
    assert stored.startswith(crypto_hardening.ENVELOPE_PREFIX)
    assert "jwt-rahasia" not in stored
    assert crypto_hardening.read_secret_json(path) == secret


def test_dpapi_corrupt_file_fails_honestly(tmp_path):
    crypto_hardening.set_backend(FakeDPAPI())
    path = tmp_path / "token.txt"
    path.write_text(crypto_hardening.ENVELOPE_PREFIX + "!!!rusak",
                    encoding="utf-8")
    with pytest.raises(crypto_hardening.CryptoError):
        crypto_hardening.read_secret_text(path)


def test_license_store_encrypted_with_fake_dpapi(tmp_path, monkeypatch):
    crypto_hardening.set_backend(FakeDPAPI())
    monkeypatch.setenv("AVELO_LICENSE_CONFIG",
                       str(tmp_path / "license.json"))
    license_client.save_store({"license_key": "kunci-tes",
                               "tier": "team"})
    stored = (tmp_path / "license.json").read_text(encoding="utf-8")
    assert "kunci-tes" not in stored
    assert license_client.load_store()["tier"] == "team"


def test_master_token_file_encrypted(tmp_path, monkeypatch):
    crypto_hardening.set_backend(FakeDPAPI())
    path = tmp_path / "token.txt"
    monkeypatch.setattr(agentctl, "TOKEN_FILE", path)
    agentctl.write_master_token("token-master-tes")
    assert "token-master-tes" not in path.read_text(encoding="utf-8")
    assert agentctl.read_master_token() == "token-master-tes"


def test_integrity_modified_blocks_pro_and_bebas(monkeypatch):
    monkeypatch.setattr(agent, "_INTEGRITY", {
        "ok": False, "modified": True, "checked": 3,
        "changed": ["agent.py"], "detail": "file inti berubah"})
    with pytest.raises(Exception) as exc:
        agent._require_license_feature("layered_detection")
    assert exc.value.status_code == 403
    monkeypatch.setattr(
        license_client, "status",
        lambda **kwargs: {"tier": "team", "plan": "Team Plan",
                          "features": ["layered_detection"]})
    import avelo_core
    monkeypatch.setattr(
        avelo_core, "effective_security_mode",
        lambda tier, path=None: {"mode": "free",
                                 "reset_to_balanced": False})
    state = agent._security_mode_state()
    assert state["mode"] == "balanced"
    assert state["integrity_blocked"] is True


def test_integrity_status_detects_change(tmp_path):
    (tmp_path / "agent.py").write_text("x = 1\n", encoding="utf-8")
    digest = hashlib.sha256(b"x = 1\n").hexdigest()
    (tmp_path / "integrity.json").write_text(
        json.dumps({"agent.py": digest}), encoding="utf-8")
    assert crypto_hardening.integrity_status(tmp_path)["ok"] is True
    (tmp_path / "agent.py").write_text("x = 2\n", encoding="utf-8")
    status = crypto_hardening.integrity_status(tmp_path)
    assert status["modified"] is True
    assert status["changed"] == ["agent.py"]


def test_doctor_crypto_checks(monkeypatch):
    monkeypatch.setattr(
        license_client, "status",
        lambda **kwargs: {"tier": "team", "plan": "Team Plan",
                          "features": []})
    client = TestClient(agent.app)
    resp = client.get(
        "/doctor",
        headers=signed(agent.AGENT_TOKEN, "GET", "/doctor"))
    assert resp.status_code == 200
    names = {c["name"] for c in resp.json()["checks"]}
    assert {"request_signing", "dpapi", "integrity",
            "transport"} <= names


def test_agentctl_doctor_crypto_checks():
    result = agentctl.doctor_checks()
    names = {c["name"] for c in result["checks"]}
    assert "Request signing" in names
    assert "DPAPI" in names
    assert any("Integrit" in name for name in names)
    assert "Transport" in names
