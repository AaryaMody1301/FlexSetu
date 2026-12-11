from fastapi.testclient import TestClient
import pytest

from flexsetu.main import create_app


def test_health_and_capabilities(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    monkeypatch.delenv("FLEXSETU_DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "service": "flexsetu", "phase": "5", "mode": "offline"}
        data = client.get("/v1/capabilities").json()
        assert data["phase"] == 5
        assert data["data_foundation_implemented"] is True
        assert data["database_configured"] is False
        assert data["external_provider_calls_enabled"] is False
        assert data["business_mutations_enabled"] is False
        assert data["workflow_mutation_surface"] == "authenticated local CLI only"
        assert data["voice_execution_authority"] is False
        assert data["phase_5_complete"] is False
        assert data["enterprise_hosted_integration_enabled"] is False
        assert data["gemini_enterprise_connected"] is False
        assert client.post("/v1/orders").status_code == 405
        assert client.post("/v1/commitments").status_code == 404
        assert client.post("/v1/reservations").status_code == 404
        assert client.get("/readyz").status_code == 503
        assert client.get("/v1/inventory").status_code == 503


def test_external_mode_prevents_startup(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "developer_free")
    with pytest.raises(RuntimeError, match="offline mode only"):
        with TestClient(create_app()):
            pytest.fail("External mode must not start")
