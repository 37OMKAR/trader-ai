from pathlib import Path

from fastapi.testclient import TestClient

import apps.api.app.api.endpoints.connections as c
from apps.api.app.main import app


def test_save_key_local_only_and_preserves_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("LONGCAT_API_KEY=abc\n")
    monkeypatch.setattr(c, "ENV_PATH", env)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    remote = TestClient(app, client=("10.0.0.5", 5000))
    assert remote.post("/api/v1/connections", json={"name": "TELEGRAM_CHAT_ID", "value": "12345678"}).status_code == 403
    local = TestClient(app, client=("127.0.0.1", 5000))
    r = local.post("/api/v1/connections", json={"name": "TELEGRAM_CHAT_ID", "value": "12345678"})
    assert r.status_code == 200 and r.json()["set"] and "value" not in r.json()
    assert env.read_text().splitlines() == ["LONGCAT_API_KEY=abc", "TELEGRAM_CHAT_ID=12345678"]
    assert local.post("/api/v1/connections", json={"name": "LONGCAT_API_KEY", "value": "x"}).status_code == 400
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)


def test_daily_limit_is_a_plain_number(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("")
    monkeypatch.setattr(c, "ENV_PATH", env)
    local = TestClient(app, client=("127.0.0.1", 5000))
    assert local.post("/api/v1/connections", json={"name": "LONGCAT_DAILY_TOKEN_LIMIT", "value": "abc"}).status_code == 400
    r = local.post("/api/v1/connections", json={"name": "LONGCAT_DAILY_TOKEN_LIMIT", "value": "3000000"})
    assert r.status_code == 200 and r.json()["value"] == "3000000"
    monkeypatch.delenv("LONGCAT_DAILY_TOKEN_LIMIT", raising=False)
