"""Local preparation never enables hosted work or exposes raw identity tokens."""
import json
import os
from pathlib import Path

import pytest

from flexsetu.__main__ import main
from flexsetu import enterprise_cli,enterprise_demo
from test_enterprise_config import target


def test_status_and_registration_artifact_work_without_database_or_credentials(tmp_path,monkeypatch,capsys):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.delenv("FLEXSETU_DATABASE_URL",raising=False)
    monkeypatch.setenv("FLEXSETU_ENTERPRISE_ENABLED","true")
    assert main(["enterprise-status"])==0
    report=json.loads(capsys.readouterr().out)
    assert report["status"]=="BLOCKED" and not report["deployment_enabled"]
    path=tmp_path/"target.json";path.write_text(json.dumps(target()))
    assert main(["enterprise-registration-artifact",str(path)])==0
    artifact=json.loads(capsys.readouterr().out)
    assert artifact["execution_enabled"] is False
    assert not artifact["resource_access_verified"]
    assert "Authorization" not in json.dumps(artifact)


@pytest.mark.parametrize("text",['{"project_id":"x","project_id":"y"}', '{"x":NaN}',
    '['*2000+'0'+']'*2000, '"'+'x'*17000+'"'])
def test_bad_artifact_json_is_bounded_and_sanitized(tmp_path,monkeypatch,capsys,text):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    path=tmp_path/"input.json";path.write_text(text)
    assert main(["enterprise-registration-artifact",str(path)])==2
    output=capsys.readouterr()
    assert not output.out and output.err and text not in output.err


def test_identity_file_requires_private_regular_owner_file(tmp_path):
    path=tmp_path/"identity.token";path.write_text("synthetic.jwt.value\n");path.chmod(0o600)
    assert enterprise_cli._identity_token(path)=="synthetic.jwt.value"
    link=tmp_path/"link";link.symlink_to(path)
    with pytest.raises((OSError,ValueError)):
        enterprise_cli._identity_token(link)
    if os.name=="posix":
        path.chmod(0o644)
        with pytest.raises(ValueError):
            enterprise_cli._identity_token(path)
    path.chmod(0o600);path.write_text("x"*17000)
    with pytest.raises(ValueError):
        enterprise_cli._identity_token(path)
    with pytest.raises(ValueError):
        enterprise_cli._identity_token(tmp_path)


@pytest.mark.parametrize("url",["postgresql://x@127.0.0.1/live", "postgresql://x@remote.invalid/flexsetu_test"])
def test_demo_never_connects_to_non_test_or_remote_database(url,monkeypatch):
    monkeypatch.setattr(enterprise_demo.Database,"connect",lambda *_:pytest.fail("Must reject before connecting"))
    with pytest.raises(ValueError):
        enterprise_demo.run_demo(url)


@pytest.mark.postgres
def test_actual_enterprise_demo_uses_signed_identity_real_tools_and_actual_runner(postgres_url,monkeypatch,capsys):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.setenv("FLEXSETU_TEST_DATABASE_URL",postgres_url)
    assert main(["enterprise-demo"])==0
    report=json.loads(capsys.readouterr().out)
    assert report["status"]=="LOCAL_PREPARATION_VERIFIED"
    assert report["phase_complete"] is False and report["enterprise_connected"] is False
    assert report["external_inference_performed"] is False and report["hosted_identity_verified"] is False
    assert len(report["tools_exercised"])==5 and report["tool_calls_preserved_database_records"]
    assert report["adk_contract"]["completed"] and report["adk_contract"]["tool_response_count"]==2
    assert report["revoked_binding_rejected"] and len(report["safety_rejections"])==3
    assert report["first_bucket_proposed_allocations"]=={"A":20,"B":10,"C":30}
    assert report["actual_delivered_units"]==0 and report["isolated_schema_removed"]
    assert "BEGIN PRIVATE KEY" not in json.dumps(report)


@pytest.mark.postgres
def test_failed_demo_removes_only_its_owned_schema(postgres_url,monkeypatch):
    from flexsetu.database import Database
    db=Database(postgres_url)
    def schemas():
        with db.connect() as conn:
            return {r["nspname"] for r in conn.execute("SELECT nspname FROM pg_namespace").fetchall()}
    before=schemas()
    monkeypatch.setattr(enterprise_demo,"_run",lambda *_:(_ for _ in ()).throw(RuntimeError("injected")))
    with pytest.raises(RuntimeError):
        enterprise_demo.run_demo(postgres_url)
    assert schemas()==before


def test_hosted_mode_still_fails_closed_even_with_activation_flag(monkeypatch,capsys):
    monkeypatch.setenv("FLEXSETU_MODE","sponsored_enterprise")
    monkeypatch.setenv("FLEXSETU_ENTERPRISE_ENABLED","true")
    assert main(["enterprise-status"])==2
    assert not capsys.readouterr().out
