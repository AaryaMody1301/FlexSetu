"""Real local CLI identity storage and non-authorizing error paths."""
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from flexsetu.__main__ import main
from flexsetu.authorization import authenticate
from flexsetu.main import create_app
from flexsetu import workflow_cli
from test_workflow import recovery, prepared


def private_file(path: Path, text: str):
    path.write_text(text, encoding="ascii")
    path.chmod(0o600)
    return path


def configure_cli(monkeypatch, db):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    monkeypatch.setenv("FLEXSETU_DATABASE_URL", db.url)
    # The production CLI uses public. Tests select their isolated real schema,
    # preserving actual Psycopg transactions and credential authentication.
    monkeypatch.setattr(workflow_cli, "Database", lambda url: db)


@pytest.mark.postgres
def test_cli_provisions_private_credential_without_printing_or_overwriting(seeded_db, tmp_path, monkeypatch, capsys):
    configure_cli(monkeypatch, seeded_db)
    path = tmp_path / "planner.credential"
    args = ["workflow-principal", "cli-planner", "planner", "--token-file", str(path)]
    assert main(args) == 0
    output = capsys.readouterr()
    assert json.loads(output.out) == {"credential_file_created": True, "credential_returned": False}
    token = path.read_text(encoding="ascii").strip()
    assert token not in output.out + output.err
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.stat().st_uid == os.getuid()
    with seeded_db.connect() as conn, conn.transaction():
        principal = authenticate(conn, workflow_cli._credential(path), {"planner"})
        assert principal["id"] == "cli-planner"
        count = conn.execute("SELECT count(*) AS n FROM local_principals").fetchone()["n"]
    assert main(["workflow-principal", "different-planner", "planner", "--token-file", str(path)]) == 2
    error = capsys.readouterr()
    assert token not in error.out + error.err and not error.out
    assert path.read_text(encoding="ascii").strip() == token
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM local_principals").fetchone()["n"] == count


@pytest.mark.postgres
def test_failed_principal_setup_removes_only_new_empty_credential(seeded_db, tmp_path, monkeypatch, capsys):
    configure_cli(monkeypatch, seeded_db)
    path = tmp_path / "invalid.credential"
    assert main(["workflow-principal", "cli-invalid", "customer", "--customer-id", "MISSING",
                 "--token-file", str(path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and not path.exists()
    with seeded_db.connect() as conn:
        assert conn.execute("SELECT 1 FROM local_principals WHERE id='cli-invalid'").fetchone() is None


@pytest.mark.parametrize("payload", ['{"accepted":true,"accepted":false}', '{"accepted":NaN}',
                                     '{"accepted":Infinity}', '[' * 2000 + '0' + ']' * 2000,
                                     '{"broken":', '"' + 'x' * 262144 + '"'])
def test_cli_invalid_json_is_bounded_sanitized_and_never_calls_consent(tmp_path, monkeypatch, capsys, payload):
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    monkeypatch.setenv("FLEXSETU_DATABASE_URL", "postgresql://local@127.0.0.1:55432/flexsetu_test")
    monkeypatch.setattr(workflow_cli, "Database", lambda url: object())
    token = "fs4-" + secrets.token_urlsafe(32)
    credential = private_file(tmp_path / "credential", token)
    data = tmp_path / "request.json"
    data.write_text(payload, encoding="utf-8")
    def forbidden(*args, **kwargs):
        pytest.fail("Malformed JSON must not invoke consent capture.")
    monkeypatch.setattr("flexsetu.consent.confirm_consent", forbidden)
    assert main(["workflow-consent-confirm", str(data), "--credential-file", str(credential)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert token not in captured.err and payload not in captured.err
    assert len(captured.err) < 250


@pytest.mark.parametrize("kind", ["world_readable", "symlink", "too_large", "directory", "non_ascii"])
def test_cli_rejects_unsafe_credential_files(tmp_path, monkeypatch, capsys, kind):
    if os.name != "posix" and kind in {"world_readable", "symlink"}:
        pytest.skip("POSIX ownership/no-follow behavior; Windows ACLs are unverified.")
    monkeypatch.setenv("FLEXSETU_MODE", "offline")
    monkeypatch.setenv("FLEXSETU_DATABASE_URL", "postgresql://local@127.0.0.1:55432/flexsetu_test")
    monkeypatch.setattr(workflow_cli, "Database", lambda url: object())
    token = "fs4-" + secrets.token_urlsafe(32)
    path = private_file(tmp_path / "credential", token)
    if kind == "world_readable":
        path.chmod(0o644)
    elif kind == "symlink":
        link = tmp_path / "credential-link"
        link.symlink_to(path)
        path = link
    elif kind == "too_large":
        path.write_text(token * 10, encoding="ascii")
    elif kind == "directory":
        path.unlink()
        path.mkdir()
    else:
        path.write_bytes("é".encode("utf-8"))
    assert main(["workflow-inspect", "0" * 64, "--credential-file", str(path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and token not in captured.err


def test_workflow_json_fifo_is_rejected_without_waiting_for_writer(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("Named pipes require POSIX.")
    fifo = tmp_path / "request.fifo"
    os.mkfifo(fifo)
    # A real no-writer FIFO used to block read_text despite its stat size of zero.
    # Keep the regression itself bounded even if the original defect returns.
    script = """from pathlib import Path
from flexsetu.workflow_cli import _read
import sys
try:
    _read(Path(sys.argv[1]))
except ValueError:
    sys.exit(0)
sys.exit(3)
"""
    result = subprocess.run([sys.executable, "-c", script, str(fifo)],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode == 0 and not result.stdout and not result.stderr


@pytest.mark.postgres
@pytest.mark.parametrize("payload", [
    {"challenge_id": "phase3-confirmation", "terms_hash": "0" * 64, "accepted": True,
     "actor": "customer-A"},
    {"session_id": "voice-demo", "proposal_hash": "0" * 64, "confirmed": True},
])
def test_cli_cannot_import_phase3_confirmation_or_actor_labels(recovery, tmp_path, monkeypatch, capsys, payload):
    db, tokens, _, _, _, _ = prepared(recovery)
    configure_cli(monkeypatch, db)
    path = tmp_path / "request.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    credential = private_file(tmp_path / "credential", tokens["A"])
    with db.connect() as conn:
        before = conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"]
    assert main(["workflow-consent-confirm", str(path), "--credential-file", str(credential)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and tokens["A"] not in captured.err
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM consents").fetchone()["n"] == before


@pytest.mark.postgres
def test_authenticated_inspection_and_http_boundary(recovery, tmp_path, monkeypatch, capsys):
    db, tokens, _, proposal, _, _ = prepared(recovery)
    configure_cli(monkeypatch, db)
    credential = private_file(tmp_path / "credential", tokens["manager"])
    assert main(["workflow-inspect", proposal["plan_hash"], "--credential-file", str(credential)]) == 0
    captured = capsys.readouterr()
    view = json.loads(captured.out)
    assert view["run"]["state"] == "APPROVED"
    assert tokens["manager"] not in captured.out + captured.err
    with TestClient(create_app(database=db)) as client:
        assert client.get("/readyz").status_code == 200
        for path in ("/v1/consents", "/v1/approvals", "/v1/workflow/commit", "/v1/reservations"):
            assert client.post(path, json={"accepted": True}).status_code in {404, 405}
        data = client.get("/v1/capabilities").json()
        assert data["workflow_mutation_surface"] == "authenticated local CLI only"
        assert data["business_mutations_enabled"] is False
    with db.connect() as conn:
        assert conn.execute("SELECT reserved FROM inventory").fetchone()["reserved"] == 0
