"""The installed demonstration is isolated from provider and database state."""
import json

import pytest

from flexsetu import showcase, __version__
from flexsetu.__main__ import main


def test_replay_scores_arrivals_and_escalates_without_authority(monkeypatch, capsys):
    monkeypatch.setenv("FLEXSETU_DATABASE_URL", "not-a-connection")
    monkeypatch.setenv("GEMINI_API_KEY", "unused-local-test")
    monkeypatch.setattr("psycopg.connect", lambda *a, **kw: pytest.fail("unexpected DB"))
    monkeypatch.setattr("socket.socket.connect", lambda *a: pytest.fail("unexpected network"))
    assert main(["showcase", "--json"]) == 0
    output = capsys.readouterr().out
    assert "unused-local-test" not in output and "not-a-connection" not in output
    r = json.loads(output)
    assert r == showcase.walkthrough()
    assert r["version"] == __version__
    assert r["session_minimums"] == {"A": 20, "B": 10}
    assert r["fcfs"]["today"] == {"A": 40, "B": 20, "C": 0}
    assert r["proposal"]["today"] == {"A": 20, "B": 10, "C": 30}
    assert r["proposal"]["original_fill"] == r["fcfs"]["original_fill"] == .6
    assert r["fcfs"]["minimums_met"] == 2 and r["proposal"]["minimums_met"] == 3
    assert r["proposal"]["outcome"] == "RECOVERED" and r["proposal"]["solver"] == "OPTIMAL"
    assert r["truck_cancelled"]["unfilled"] == 40
    assert r["refusal"] == r["truck_cancelled"]["outcome"] == "ESCALATED"
    assert not r["authenticated_consent"] and not r["authorized_for_execution"]
    assert r["gemini_requests"] == 0


@pytest.mark.parametrize("corruption", ["terms", "order", "refusal", "authority", "allocation"])
def test_fail_closed_on_bad_replay(monkeypatch, corruption):
    accepted, refused = showcase.demo(), showcase.demo(True)
    if corruption == "terms":
        accepted["conversations"][0]["confirmations"][0]["terms"]["remainder"] += 1
    elif corruption == "order":
        accepted["plan"]["scenario"]["orders"][0]["quantity"] += 1
    elif corruption == "refusal":
        refused["conversations"][0]["confirmations"] = accepted["conversations"][0]["confirmations"]
    elif corruption == "authority":
        accepted["authorized_for_execution"] = True
    else:
        accepted["plan"]["allocations"][0]["quantity"] += 1
    monkeypatch.setattr(showcase, "demo", lambda refusal=False: refused if refusal else accepted)
    with pytest.raises(ValueError):
        showcase.walkthrough()


def test_launcher_never_exposes_database_or_live_mode(monkeypatch, capsys):
    import uvicorn
    import flexsetu.workspace

    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(flexsetu.workspace, "installed", lambda: True)
    monkeypatch.setenv("FLEXSETU_DATABASE_URL", "secret-example")
    assert main(["showcase", "--serve"]) == 2
    monkeypatch.delenv("FLEXSETU_DATABASE_URL")
    monkeypatch.setattr(showcase, "validate_mode", lambda: "developer_free")
    assert main(["showcase", "--serve"]) == 2
    monkeypatch.setattr(showcase, "validate_mode", lambda: "offline")
    monkeypatch.setattr(flexsetu.workspace, "installed", lambda: False)
    assert main(["showcase", "--serve"]) == 2
    assert not calls
    monkeypatch.setattr(flexsetu.workspace, "installed", lambda: True)
    assert main(["showcase", "--serve"]) == 0
    assert calls == [dict(host="127.0.0.1", port=8765, ws_max_size=16384, ws_max_queue=16,
                          access_log=False, proxy_headers=False, log_level="warning")]
    output = capsys.readouterr()
    assert "secret-example" not in output.err + output.out
    assert "Unset FLEXSETU_DATABASE_URL" in output.err and "Workspace missing" in output.err
    assert "40 unfilled" in output.out and "3/3 minimums" in output.out
