from fastapi.testclient import TestClient
import pytest

from flexsetu.main import create_app


def test_health_and_capabilities(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    with TestClient(create_app()) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "service": "flexsetu", "phase": "0", "mode": "offline"}
        data = client.get("/v1/capabilities").json()
        assert data["phase"] == 0
        assert all(value is False for key, value in data.items() if key not in {"phase", "mode"})
        assert client.post("/v1/orders").status_code == 404
        assert client.post("/v1/commitments").status_code == 404


def test_external_mode_prevents_startup(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "developer_free")
    with pytest.raises(RuntimeError, match="offline mode only"):
        with TestClient(create_app()):
            pytest.fail("External mode must not start")
