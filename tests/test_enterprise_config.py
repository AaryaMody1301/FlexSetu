"""Resource syntax never establishes sponsored access or enables cloud writes."""
import json
import subprocess
import sys

from pydantic import ValidationError
import pytest

from flexsetu.enterprise_config import RegistrationTarget, readiness, registration_artifact


def target():
    return dict(project_id="flexsetu-synthetic", app_id="synthetic-app",
                reasoning_engine="projects/123456789/locations/us-central1/reasoningEngines/123")


def test_readiness_and_valid_artifact_never_claim_access_or_enable_execution():
    report = readiness()
    assert report["status"]=="BLOCKED" and not report["phase_complete"]
    artifact = registration_artifact(target())
    assert artifact["resource_access_verified"] is False and artifact["execution_enabled"] is False
    assert artifact["request"]["body"]["displayName"]=="FlexSetu"
    assert artifact["request"]["url"].startswith("https://global-discoveryengine.googleapis.com/v1alpha/")
    assert "authorizationConfig" not in artifact["request"]["body"]
    assert len(artifact["readiness"]["required_evidence"])>=7


def test_optional_authorization_reference_is_only_a_nonexecuting_reference():
    result = registration_artifact({**target(), "endpoint_location":"eu",
        "authorization_resource":"projects/123456789/locations/global/authorizations/synthetic-oauth"})
    assert result["request"]["body"]["authorizationConfig"]["toolAuthorizations"]==[
        "projects/123456789/locations/global/authorizations/synthetic-oauth"]
    assert not result["execution_enabled"]


@pytest.mark.parametrize("field,value", [
    ("project_id","../other"),("project_id",True),("project_id","x\nforged"),
    ("app_id","app?auth=secret"),("app_id","x/../../other"),
    ("endpoint_location","attacker.invalid"),("reasoning_engine","https://attacker.invalid"),
    ("reasoning_engine","projects/name/locations/us/reasoningEngines/123"),
    ("authorization_resource","projects/123/locations/eu/authorizations/x"),
    ("client_secret","never-accepted"),("registration_enabled",True),
])
def test_untrusted_or_authorizing_target_fields_are_rejected(field,value):
    with pytest.raises(ValidationError):
        RegistrationTarget.model_validate({**target(),field:value})


def test_status_works_without_initializing_optional_google_libraries():
    code = "import sys,json;from flexsetu.enterprise_config import readiness;print(json.dumps({'status':readiness()['status'],'google_imported':any(n.startswith('google.') for n in sys.modules)}))"
    result = subprocess.run([sys.executable,"-c",code],capture_output=True,text=True,timeout=10,check=True)
    assert json.loads(result.stdout)=={"status":"BLOCKED","google_imported":False}
