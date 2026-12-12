"""Non-executing Enterprise readiness and registration artifact preparation.

There is deliberately no cloud client, credential discovery, deployment or
registration method here. A syntactically valid resource is not verified access.
"""
from typing import Annotated, Literal

from pydantic import Field

from flexsetu.planning import Contract

ProjectId = Annotated[str, Field(strict=True, pattern=r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")]
AppId = Annotated[str, Field(strict=True, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}$")]


class RegistrationTarget(Contract):
    project_id: ProjectId
    app_id: AppId
    endpoint_location: Literal["global", "us", "eu"] = "global"
    reasoning_engine: Annotated[str, Field(strict=True, max_length=200,
        pattern=r"^projects/[0-9]{1,20}/locations/[a-z][a-z0-9-]{1,39}/reasoningEngines/[0-9]{1,30}$")]
    authorization_resource: Annotated[str, Field(strict=True, max_length=200,
        pattern=r"^projects/[0-9]{1,20}/locations/global/authorizations/[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")] | None = None


def readiness() -> dict:
    return {
        "phase": 5, "status": "BLOCKED", "phase_complete": False,
        "local_preparation_implemented": True, "enterprise_connected": False,
        "hosted_agent_deployed": False, "hosted_identity_verified": False,
        "registration_enabled": False, "deployment_enabled": False,
        "external_inference_performed": False,
        "reason": "Sponsored Enterprise access and hosting have not been verified; hosted integration stays disabled.",
        "required_evidence": [
            "Organizer-sponsored Enterprise license and existing app, with no personal overage liability.",
            "Sponsored Agent Runtime hosting and model usage; credits alone do not establish eligibility or zero liability.",
            "Enterprise Admin role, enabled Discovery Engine API and sufficient registration quota.",
            "Hosted agent resource and least-privilege cross-project IAM when applicable.",
            "Verified ingress identity/authentication contract; an email or session user_id alone is not authority.",
            "Authorized private connectivity to the backend; the local loopback database is not remotely accessible.",
            "Reviewed Model Armor/application protection, OAuth scopes and secret handling.",
            "Genuine hosted registration, end-user identity, tool invocation and failure evidence.",
        ],
        "limitations": [
            "Local pinned-signature identity tests do not establish a real Enterprise identity.",
            "Scripted ADK execution proves SDK/tool compatibility, not Gemini reasoning or hosted integration.",
            "No model consent, approval, stock mutation, commitment or outbox execution tool is registered.",
            "Phase 3 full live conversation acceptance remains partial.",
        ],
    }


def registration_artifact(target: RegistrationTarget | dict) -> dict:
    target = RegistrationTarget.model_validate(target.model_dump() if isinstance(target, RegistrationTarget) else target)
    body = {
        "displayName": "FlexSetu",
        "description": "Supply chain recovery intelligence. Proposals only; customer consent and manager approval remain in the backend.",
        "adkAgentDefinition": {"provisionedReasoningEngine": {"reasoningEngine": target.reasoning_engine}},
    }
    if target.authorization_resource:
        body["authorizationConfig"] = {"toolAuthorizations": [target.authorization_resource]}
    url = (f"https://{target.endpoint_location}-discoveryengine.googleapis.com/v1alpha/projects/"
           f"{target.project_id}/locations/global/collections/default_collection/engines/"
           f"{target.app_id}/assistants/default_assistant/agents")
    return {
        "artifact_kind": "unexecuted_registration_request", "product": "FlexSetu",
        "resource_access_verified": False, "requires_manual_review": True,
        "execution_enabled": False, "enterprise_connected": False,
        "request": {"method": "POST", "url": url, "body": body},
        "readiness": readiness(),
        "warning": "This file sends no request, deploys no agent and proves no cloud access. Do not execute without verified sponsored prerequisites.",
    }
