"""Independent regressions for failed/cancelled SDK cleanup capabilities."""
import asyncio

import pytest

from flexsetu.enterprise_agent import run_scripted_agent


class LocalService:
    def __init__(self):
        self.closed = False

    def call(self, name, payload):
        return {"ok": True, "authorized_for_execution": False}

    def close(self):
        self.closed = True


def call():
    return [{"name": "incident_summary", "arguments": {"incident_id": "INC-SHORTAGE-001"}}]


def test_runner_cleanup_failure_invalidates_otherwise_completed_capability(monkeypatch):
    from google.adk.runners import Runner

    async def failed_close(self):
        raise RuntimeError("private cleanup details")

    monkeypatch.setattr(Runner, "close", failed_close)
    service = LocalService()
    result = asyncio.run(run_scripted_agent(service, call()))
    assert result["status"] == "SDK_CLEANUP_FAILED"
    assert not result["completed"] and not result["cleanup_completed"]
    assert service.closed


def test_cancellation_during_cleanup_also_invalidates_capability(monkeypatch):
    from google.adk.runners import Runner

    async def cancelled_close(self):
        raise asyncio.CancelledError

    monkeypatch.setattr(Runner, "close", cancelled_close)
    service = LocalService()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_scripted_agent(service, call()))
    assert service.closed
