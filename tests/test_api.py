from fastapi.testclient import TestClient
import pytest

from flexsetu.main import create_app


def test_health_and_capabilities(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    monkeypatch.delenv("FLEXSETU_DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "service": "flexsetu", "phase": "8", "mode": "offline"}
        data = client.get("/v1/capabilities").json()
        assert data["phase"] == 8
        assert data["offline_showcase_cli_implemented"] is True
        assert data["offline_qualification_cli_implemented"] is True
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


def test_workspace_fail_closed_when_unbuilt(tmp_path, monkeypatch):
    from flexsetu import workspace
    monkeypatch.setattr(workspace, "_assets", tmp_path)
    with TestClient(create_app()) as client:
        assert client.get("/").status_code == 503
        assert not client.get("/v1/capabilities").json()["workspace_installed"]
        assert client.get("/voice").status_code == 200


def test_workspace_static_allowlist_and_no_authority(tmp_path, monkeypatch):
    from flexsetu import workspace
    monkeypatch.setattr(workspace, "_assets", tmp_path)
    for name in (*workspace._types, "hidden.txt"):
        (tmp_path / name).write_text(name)
    with TestClient(create_app()) as client:
        page = client.get("/")
        assert page.status_code == 200 and page.text == "index.html"
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
        assert "microphone=()" in page.headers["Permissions-Policy"]
        assert client.get("/workspace/hidden.txt").status_code == 404
        assert client.get("/workspace/workspace.js").headers["X-Content-Type-Options"] == "nosniff"
        caps = client.get("/v1/capabilities").json()
        assert caps["workspace_installed"] and caps["manager_review_file_handoff"]
        assert not caps["browser_approval_enabled"] and not caps["phase_5_complete"]
        for path in ("/", "/workspace/approval", "/v1/approvals", "/v1/consents", "/v1/workflow/commit"):
            assert client.post(path, json={"reviewed":True}).status_code in (404,405)
