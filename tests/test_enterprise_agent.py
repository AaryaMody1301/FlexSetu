"""Actual pinned ADK dispatch with a controlled model, not inference accuracy.

The fake scoped service isolates SDK conformance. PostgreSQL/identity/tool
integration is verified separately against the actual service, never SQLite.
"""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from flexsetu.enterprise_agent import (
    ALLOWED_TOOLS, HarnessFailure, ScriptedToolModel, build_local_agent, run_scripted_agent,
)


class ControlledService:
    def __init__(self, *, reject=False):
        self.calls = []
        self.reject = reject
        self.closed = False
        self.credential = "synthetic-private-credential-never-in-model-state"

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        if self.reject:
            raise RuntimeError("private database/key detail must not be emitted")
        return {"ok": True, "authorized_for_execution": False}

    def close(self):
        self.closed = True


def run(coroutine):
    return asyncio.run(coroutine)


def script():
    incident = {"incident_id": "INC-SHORTAGE-001"}
    planning = {**incident, "buckets": ["2026-12-01T18:00:00Z", "2026-12-02T18:00:00Z"]}
    return [
        {"name": "incident_summary", "arguments": incident},
        {"name": "planning_snapshot", "arguments": planning},
        {"name": "solve_recovery", "arguments": planning},
        {"name": "simulate_recovery", "arguments": {**incident, "plan_ref": "test-plan"}},
        {"name": "recovery_status", "arguments": {**incident, "plan_hash": "a"*64}},
    ]


def test_actual_typed_function_tool_declarations_have_no_identity_or_mutations():
    from google.adk.agents import Agent
    from google.adk.tools import FunctionTool
    model = ScriptedToolModel(calls=script())
    agent = build_local_agent(ControlledService(), model)
    assert isinstance(agent, Agent) and agent.model is model
    assert {tool.name for tool in agent.tools} == ALLOWED_TOOLS
    assert all(isinstance(tool, FunctionTool) for tool in agent.tools)
    for tool in agent.tools:
        declaration = tool._get_declaration()
        schema = declaration.parameters_json_schema
        assert schema["required"] == ["request"]
        assert set(schema["properties"]) == {"request"}
        assert "tool_context" not in json.dumps(schema)
    assert "credential" not in model.model_dump_json()
    assert "arguments" not in model.model_dump_json()
    assert not {"confirm", "consent", "approve", "commit", "reserve_stock"} & {t.name for t in agent.tools}


def test_actual_runner_dispatches_and_consumes_five_tool_responses_without_clients(monkeypatch):
    from google import genai
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    observed = {}
    original = Runner.run_async
    original_create = InMemorySessionService.create_session

    def no_client(*args, **kwargs):
        pytest.fail("Controlled ADK conformance must never create a Gemini/Vertex client")
    # Preserve the actual class so SDK type annotations remain meaningful.
    monkeypatch.setattr(genai.Client, "__init__", no_client)
    async def capture_create(self, **kwargs):
        observed["session_service"] = self
        observed["initial_state"] = kwargs.get("state")
        return await original_create(self, **kwargs)
    async def capture(self, **kwargs):
        observed["config"] = kwargs["run_config"]
        observed["user_id"] = kwargs["user_id"]
        async for event in original(self, **kwargs):
            observed.setdefault("actual_events", []).append(type(event).__name__)
            yield event
    monkeypatch.setattr(InMemorySessionService, "create_session", capture_create)
    monkeypatch.setattr(Runner, "run_async", capture)
    service = ControlledService()
    report = run(run_scripted_agent(service, script()))
    assert report["completed"] and report["status"] == "COMPLETED"
    assert report["tool_response_count"] == 5 and len(service.calls) == 5
    assert {name for name, _ in service.calls} == ALLOWED_TOOLS
    assert report["runner_final_response_observed"]
    assert report["inference_performed"] is False and report["enterprise_connected"] is False
    assert report["mode"] == "scripted_adk_contract_test"
    assert report["sdk_versions"] == {"google-adk": "2.15.1", "google-genai": "2.34.0"}
    assert report["cleanup_completed"] and observed["session_service"].sessions == {}
    assert observed["session_service"].user_state == observed["session_service"].app_state == {}
    assert observed["initial_state"] == {}
    assert observed["user_id"].startswith("local-") and service.credential not in json.dumps(report)
    assert observed["config"].max_llm_calls == 16
    assert observed["config"].telemetry.capture_message_content.value == "NO_CONTENT"
    assert set(observed["actual_events"]) == {"Event"}
    assert not service.closed  # A completed run may reuse its scoped service/cache.


def test_rejected_scoped_service_errors_are_sanitized_and_do_not_become_success():
    service = ControlledService(reject=True)
    report = run(run_scripted_agent(service, script()[:1]))
    assert report["status"] == "TOOL_REJECTED" and not report["completed"]
    assert report["runner_final_response_observed"] and report["tool_response_count"] == 1
    assert report["tool_results"] == [{"name": "incident_summary", "status": "rejected", "code": "SCOPED_TOOL_REJECTED"}]
    assert "private database" not in json.dumps(report)
    assert service.closed


@pytest.mark.parametrize("calls", [[], script()*3, "not-a-script", [{"name": "commit", "arguments": {}}]])
def test_invalid_scripts_never_dispatch(calls):
    service = ControlledService()
    with pytest.raises(ValueError):
        run(run_scripted_agent(service, calls))
    assert not service.calls


def test_payload_injection_is_rejected_before_runner_and_never_echoed():
    secret = "synthetic-private-payload-value"
    service = ControlledService()
    with pytest.raises(HarnessFailure, match="SCRIPTED_ARGUMENTS_REJECTED") as error:
        run(run_scripted_agent(service, [{"name": "incident_summary", "arguments": {
            "incident_id": "INC-SHORTAGE-001", "role": "manager", "token": secret}}]))
    assert secret not in str(error.value) and not service.calls


@pytest.mark.parametrize("value", [float("nan"), {"x": "a"*20000}])
def test_nonfinite_or_oversized_script_arguments_are_bounded(value):
    with pytest.raises((HarnessFailure, ValueError)):
        ScriptedToolModel(calls=[{"name": "incident_summary", "arguments": {"value": value}}])


def test_no_real_provider_names_or_arbitrary_subclass_can_be_used():
    service = ControlledService()
    with pytest.raises(ValueError, match="controlled local"):
        build_local_agent(service, "gemini-3.8-live")
    class Untrusted(ScriptedToolModel):
        pass
    with pytest.raises(ValueError, match="controlled local"):
        build_local_agent(service, Untrusted(calls=script()))


@pytest.mark.parametrize("kwargs", [{"timeout_seconds": 0}, {"timeout_seconds": True},
                                     {"timeout_seconds": 31}, {"max_events": 0}, {"max_events": 65}])
def test_runner_bounds_are_explicit(kwargs):
    with pytest.raises(ValueError, match="bounded"):
        run(run_scripted_agent(ControlledService(), script()[:1], **kwargs))


def test_event_budget_invalidates_service_and_erases_sdk_memory(monkeypatch):
    from google.adk.sessions import InMemorySessionService
    saved = []
    original = InMemorySessionService.create_session
    async def capture(self, **kwargs):
        saved.append(self)
        return await original(self, **kwargs)
    monkeypatch.setattr(InMemorySessionService, "create_session", capture)
    service = ControlledService()
    report = run(run_scripted_agent(service, script()[:2], max_events=1))
    assert report["status"] == "SDK_EVENT_BUDGET_EXCEEDED" and not report["completed"]
    assert report["cleanup_completed"] and saved[0].sessions == {} and service.closed


def test_cleanup_failure_is_not_reported_as_success(monkeypatch):
    from google.adk.runners import Runner
    async def broken_close(self):
        raise RuntimeError("private cleanup detail")
    monkeypatch.setattr(Runner, "close", broken_close)
    service = ControlledService()
    report = run(run_scripted_agent(service, script()[:1]))
    assert not report["completed"] and not report["cleanup_completed"]
    assert report["status"] == "SDK_CLEANUP_FAILED"
    assert "private cleanup" not in json.dumps(report)
    assert service.closed


def test_actual_runner_timeout_closes_service_and_erases_ephemeral_sessions(monkeypatch):
    from google.adk.sessions import InMemorySessionService
    stores = []
    original = InMemorySessionService.create_session
    async def capture(self, **kwargs):
        stores.append(self)
        return await original(self, **kwargs)
    async def never_finish(self, request, stream=False):
        await asyncio.Event().wait()
        if False:
            yield
    monkeypatch.setattr(InMemorySessionService, "create_session", capture)
    monkeypatch.setattr(ScriptedToolModel, "generate_content_async", never_finish)
    service = ControlledService()
    report = run(run_scripted_agent(service, script()[:1], timeout_seconds=1))
    assert report["status"] == "RUNNER_TIME_LIMIT" and not report["completed"]
    assert report["cleanup_completed"] and stores[0].sessions == {} and service.closed


def test_caller_cancellation_never_turns_into_completed_report(monkeypatch):
    from google.adk.sessions import InMemorySessionService
    stores = []
    started = None
    original = InMemorySessionService.create_session
    async def capture(self, **kwargs):
        stores.append(self)
        return await original(self, **kwargs)
    async def never_finish(self, request, stream=False):
        started.set()
        await asyncio.Event().wait()
        if False:
            yield
    monkeypatch.setattr(InMemorySessionService, "create_session", capture)
    monkeypatch.setattr(ScriptedToolModel, "generate_content_async", never_finish)
    service = ControlledService()
    async def exercise():
        nonlocal started
        started = asyncio.Event()
        task = asyncio.create_task(run_scripted_agent(service, script()[:1]))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    run(exercise())
    assert stores[0].sessions == {} and service.closed


def test_unsafe_telemetry_override_fails_before_service_use(monkeypatch):
    monkeypatch.setenv("ADK_TELEMETRY_IGNORE_RUN_CONFIG", "true")
    service = ControlledService()
    with pytest.raises(HarnessFailure, match="UNSAFE_TELEMETRY_CONFIGURATION"):
        run(run_scripted_agent(service, script()[:1]))
    assert not service.calls


def test_ordinary_module_import_does_not_load_optional_sdk():
    # A fresh interpreter is needed because other tests intentionally load SDKs.
    code = """import builtins
original=builtins.__import__
def guard(name,*args,**kwargs):
    if name.startswith('google'):raise AssertionError('optional SDK imported')
    return original(name,*args,**kwargs)
builtins.__import__=guard
import flexsetu.enterprise_agent
print('no-sdk-import')
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ, "PYTHONPATH": "src"}, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and result.stdout.strip() == "no-sdk-import"


def test_missing_optional_sdk_fails_with_safe_installation_code(monkeypatch):
    import builtins
    original = builtins.__import__
    def guard(name, *args, **kwargs):
        if name.startswith("google.adk.agents.run_config"):
            raise ImportError("private missing package path")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guard)
    with pytest.raises(HarnessFailure, match="OPTIONAL_ADK_EXTRA_REQUIRED") as error:
        run(run_scripted_agent(ControlledService(), script()[:1]))
    assert "private" not in str(error.value)


from test_enterprise_tools import (  # noqa: E402 -- shared synthetic real-PG fixture
    BUCKETS, INCIDENT, business_state, identity_material, scoped_recovery, tool_context,
)


@pytest.mark.postgres
def test_actual_oidc_postgres_optimizer_and_simpy_execute_through_adk_without_writes(tool_context):
    db, service, _, _, _ = tool_context
    stored = scoped_recovery(db)
    before = business_state(db)
    actual = [
        {"name": "incident_summary", "arguments": {"incident_id": INCIDENT}},
        {"name": "planning_snapshot", "arguments": {"incident_id": INCIDENT, "buckets": BUCKETS}},
        {"name": "solve_recovery", "arguments": {"incident_id": INCIDENT, "buckets": BUCKETS,
            "hypothetical": {"A": {"minimum": 20}, "B": {"minimum": 10}, "C": {"minimum": 30}}}},
        {"name": "recovery_status", "arguments": {"incident_id": INCIDENT, "plan_hash": stored["plan_hash"]}},
    ]
    report = run(run_scripted_agent(service, actual))
    assert report["completed"] and report["tool_response_count"] == 4
    solved = next(row["result"] for row in report["tool_results"] if row["name"] == "solve_recovery")
    assert solved["plan"]["solver"]["status"] == "OPTIMAL"
    assert solved["plan"]["validation"]["valid"] and solved["plan"]["objectives"]["weighted_minimum_shortfall"] == 0
    simulation = run(run_scripted_agent(service, [{"name": "simulate_recovery", "arguments": {
        "incident_id": INCIDENT, "plan_ref": solved["plan_ref"]}}]))
    assert simulation["completed"] and simulation["tool_response_count"] == 1
    result = simulation["tool_results"][0]["result"]["simulation"]
    assert result["valid"] and not result["constraint_violations"]
    assert business_state(db) == before
