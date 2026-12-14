"""Negative controls for the offline acceptance gate."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from flexsetu import qualification as q
from flexsetu.__main__ import main


@pytest.fixture(scope="module")
def example():
    return q._run(2)


def test_fixed_design_and_independent_scoring(example):
    families = [q.trial(i)[0] for i in range(q.COUNT)]
    assert len(set(families)) == 14 and all(families.count(f) == 10 for f in families)
    assert q.trial(139)[2].seed == 701139
    assert example[3] == q._run(2)[3]
    for i in (4, 5, 10, 11, 12, 13):
        family, report, segments, _ = q._run(i)
        assert len(segments) == len(report["rows"]) == 7
        for row in report["rows"]:
            if family == "refusal":
                assert all(a["order_id"] != "B" for a in row["realized_deliveries"])
            if family == "lead_time":
                assert row["evaluation"]["original_on_time_units"] == 0
            if family == "protected_stock":
                assert all(a["order_id"] == "C" for a in row["allocations"] if a["supply_id"] == "held-C")


@pytest.mark.parametrize("key,value", [
    ("authorized_for_execution", True), ("plan_valid", False), ("simulation_executed", False),
    ("solver_status", "UNKNOWN"), ("seed", 0), ("forecast_hash", ""), ("realizations_hash", ""),
    ("plan_input_hash", ""), ("final_hypothetical", {"B": {}}), ("contacts", 3),
    ("policy_seconds", float("nan")), ("constraint_violations", 1), ("outcome", "OK"),
    ("realized_deliveries", []), ("allocations", [{}]),
])
def test_corrupt_evidence_rejected(example, key, value):
    report = deepcopy(example[1])
    report["rows"][0][key] = value
    with pytest.raises(ValueError):
        q.verify(*q.trial(2)[1:], report)


def test_missing_policy_and_rescoring(example):
    report = deepcopy(example[1])
    report["rows"][5]["evaluation"]["weighted_unmet_minimum"] += 1
    with pytest.raises(ValueError, match="score"):
        q.verify(*q.trial(2)[1:], report)
    report["rows"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        q.verify(*q.trial(2)[1:], report)


def test_paired_reductions_keep_zero_baseline_regressions_visible():
    assert q.paired([0, 0], [1, 0])["relative_reduction"] is None
    assert q.paired([10, 0, 10], [5, 3, 10]) == dict(
        better=1, ties=1, worse=1, mean_reduction=2/3, nonzero_pairs=2, relative_reduction=.25,
        zero_pairs=1, zero_baseline_total_reduction=-3)
    assert q.interval({"one": [2, 2], "two": [-1]}) == [1, 1]
    assert q.latency(range(1, 21)) == {"median": 10.5, "p95": 19}


def test_partial_or_ambiguous_evidence_fails_closed():
    assert not q.workflow_scores([{"case": "normal", "expected_outcome_observed": False}])["passed"]
    rows = [dict(id=str(i), expected={"action": "candidate", "value": 2},
                 observed={"action": "candidate"}, language="en") for i in range(36)]
    result = q.replay_scores(rows)
    assert result["action_matches"] == 36 and not result["quantity_matches"] and not result["passed"]


def test_qualification_rejects_unsafe_targets_and_existing_output(monkeypatch, tmp_path):
    args = ["qualify", "--output", str(tmp_path / "new")]
    for url in ("", "postgresql://localhost/production", "postgresql://example.org/demo_test"):
        monkeypatch.setenv("FLEXSETU_TEST_DATABASE_URL", url)
        assert main(args) == 2
    monkeypatch.setenv("FLEXSETU_TEST_DATABASE_URL", "postgresql://localhost/demo_test")
    assert main(["qualify", "--output", str(tmp_path)]) == 2
    monkeypatch.setattr(q, "validate_mode", lambda: "developer_free")
    assert main(args) == 2
    assert not list(tmp_path.iterdir())


def test_changed_replay_exits_nonzero_and_suppresses_partial_averages(example, monkeypatch, tmp_path):
    monkeypatch.setenv("FLEXSETU_TEST_DATABASE_URL", "postgresql://localhost/demo_test")
    monkeypatch.setattr(q, "COUNT", 1)
    monkeypatch.setattr(q, "evaluate_workflows", lambda _: {"cases": []})
    monkeypatch.setattr(q, "evaluate_replay", lambda: {"cases": []})
    trials = iter([example, (*example[:3], "different")])
    monkeypatch.setattr(q, "_run", lambda _: next(trials))
    assert main(["qualify", "--output", str(tmp_path / "new")]) == 1
    report = json.loads((tmp_path / "new/summary.json").read_text())
    assert not report["passed"] and report["benchmark"] is None
    assert report["failures"] == [{"seed": 701000, "check": "decision replay mismatch"}]


def test_critical_gate_requires_every_parameter_and_stage(tmp_path):
    from conftest import CRITICAL, CriticalReport

    gate = CriticalReport(tmp_path / "gate.json")
    assert not gate.summary()["passed"]
    for name, n in CRITICAL.items():
        module, case = name.rsplit("::", 1)
        for index in range(n):
            file, _, cls = module.partition("::")
            prefix = f"tests/test_{file}.py::" + (f"{cls}::" if cls else "")
            nodeid = f"{prefix}test_{case}[{index}]"
            for stage in ("setup", "call", "teardown"):
                gate.pytest_runtest_logreport(SimpleNamespace(nodeid=nodeid, passed=True, when=stage))
    assert gate.summary()["passed"]
    gate.pytest_runtest_logreport(SimpleNamespace(nodeid=nodeid, passed=False, when="call"))
    assert not gate.summary()["passed"]


def test_safety_matrix_counts_both_shared_capacity_cases():
    from conftest import CriticalReport

    name = "distinct_recoveries_compete_for_shared_stock_and_future_supply"
    gate = CriticalReport(None)
    for index in (False, True):
        for stage in ("setup", "call", "teardown"):
            gate.pytest_runtest_logreport(SimpleNamespace(
                nodeid=f"tests/test_workflow.py::test_{name}[{index}]", passed=True, when=stage))
        record = gate.summary()["tests"]["workflow::" + name]
        assert record["required"] == 2
        assert record["passed"] == (2 if index else 1)
