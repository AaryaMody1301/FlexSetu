"""Offline Phase 7 acceptance run. See docs/phase-7-protocol.md."""
from collections import Counter, defaultdict
import csv
from dataclasses import replace
from hashlib import sha256
import json
from math import ceil, isfinite
from pathlib import Path
import platform
import random
from statistics import mean, median

import ortools
import simpy

from flexsetu import __version__
from flexsetu.benchmark import STRATEGIES, _digest, aggregate, compare, corpus_instance
from flexsetu.config import validate_mode
from flexsetu.negotiation import apply_response
from flexsetu.planning import Preference, Scenario
from flexsetu.simulation import RefusalEvent, RequirementChange, SimulationConfig, _realize
from flexsetu.validation import validate_allocations
from flexsetu.voice_cli import evaluate_replay
from flexsetu.workflow_demo import CASES, evaluate_workflows, _test_database

COUNT = 140
START = 701000
TIMES = ("policy_seconds", "solver_seconds", "simulation_seconds")
TARGETING = {"random_targeting", "priority_targeting", "flexsetu"}


def trial(index):
    seed = START + index
    k = index % 14
    bundle, family = corpus_instance(k if k < 10 else 2, seed)
    data = bundle.scenario.model_dump()
    data["id"] = f"trial-{index:03d}"
    changes, refusals = (), ()
    if k == 10:
        family = "protected_stock"
        lot = data["supply"][0]
        held = min(5, lot["quantity"])
        lot["quantity"] -= held
        data["supply"] += ({**lot, "id": "held-C", "reserved_for": "C", "quantity": held},)
    elif k == 11:
        family = "lead_time"
        data["routes"][0]["lead_buckets"] = 1
    elif k == 12:
        family = "refusal"
        refusals = (RefusalEvent(customer_id="customer-B", at_bucket=0),)
    elif k == 13:
        family = "requirement_change"
        changes = (RequirementChange(order_id="C", at_bucket=1, preference=Preference(
            minimum=data["orders"][2]["quantity"], min_bucket=1, max_delay=2)),)
    config = SimulationConfig(
        seed=seed, refusals=refusals, requirement_changes=changes,
        delay_probability_bps=10000 if family == "supplier_delay" else 0,
        cancel_probability_bps=10000 if family == "supplier_cancellation" else 0,
    )
    questions = tuple(q.model_copy(update={"contact_cost": 1}) for q in bundle.questions)
    return family, replace(bundle, scenario=Scenario.model_validate(data), questions=questions), config


class EvidenceMismatch(ValueError):
    """Static diagnostic from a failed local invariant."""


def _require(condition, reason):
    if not condition:
        raise EvidenceMismatch(reason)


def _knowledge(bundle, row):
    """Rebuild the model's permitted information from the contact ledger."""
    scenario = bundle.scenario
    strategy = row["strategy"]
    contacts = row["contacts_detail"]
    cap = 2 if strategy in TARGETING else 0
    _require(row["contacts"] == len(contacts) == row["contact_cost"] <= cap, "contact budget")
    if strategy == "oracle_idealized":
        scenario = scenario.model_copy(update={"hypothetical": bundle.truth})
    remaining = {q.id: q for q in bundle.questions}
    customers = {o.id: o.customer_id for o in scenario.orders}
    for contact in contacts:
        question = remaining.pop(contact["question_id"], None)
        _require(question is not None, "unknown or repeated question")
        answer = bundle.responses[question.id]
        _require(contact == dict(question_id=question.id, order_id=question.order_id,
                                 customer_id=customers[question.order_id], kind=question.kind,
                                 simulated_response=answer, refused=answer is None,
                                 contact_cost=question.contact_cost), "contact record")
        scenario = apply_response(scenario, question, answer)
    _require(row["plan_input_hash"] == scenario.fingerprint and
             row["final_hypothetical"] == scenario.model_dump(mode="json")["hypothetical"],
             "information mismatch")
    return scenario


def _score(scenario, truth, deliveries, row):
    """Independent accounting for this corpus (three distinct customers, due at zero)."""
    loss = 0
    met = []
    for order in scenario.orders:
        pref = truth[order.id]
        immediate = sum(a["quantity"] for a in deliveries
                        if a["order_id"] == order.id and a["arrival_bucket"] <= pref.min_bucket)
        short = max(0, pref.minimum - immediate)
        loss += order.priority * short
        met.append((order.priority, short == 0))
    demand = sum(o.quantity for o in scenario.orders)
    outstanding = demand - sum(a["quantity"] for a in deliveries)
    timely = sum(a["quantity"] for a in deliveries if a["arrival_bucket"] == 0)
    expected = dict(ordered_units=demand, remaining_unfulfilled_demand=outstanding,
                    weighted_unmet_minimum=loss, customer_minima_satisfied=sum(m for _, m in met),
                    customer_count=len(met), original_on_time_units=timely,
                    original_on_time_unit_fill=timely / demand)
    _require(all(row["evaluation"][k] == v for k, v in expected.items()), "score mismatch")
    outcome = "ESCALATED" if loss or outstanding else "RECOVERED"
    _require(row["outcome"] == outcome, "terminal outcome")
    return met


def verify(bundle, config, report):
    scenario = bundle.scenario
    forecast = scenario.model_dump(mode="json")
    rows = report["rows"]
    _require(tuple(r["strategy"] for r in rows) == STRATEGIES, "incomplete comparison")
    _require(report["scenario"] == forecast and report["contact_budget"] == 2
             and report["simulation_config"] == config.model_dump(mode="json")
             and report["evaluation_truth"] == {k: v.model_dump(mode="json") for k, v in bundle.truth.items()},
             "trial inputs")
    lots = _realize(scenario, config)
    realization_hash = sha256(json.dumps([x.model_dump() for x in lots], sort_keys=True).encode()).hexdigest()
    available = {x.supply_id: x.available_bucket for x in lots if not x.cancelled}
    blocked = {o.id for o in scenario.orders for r in config.refusals if o.customer_id == r.customer_id}
    truth = {**bundle.truth, **{c.order_id: c.preference for c in config.requirement_changes}}
    segments = {}
    for row in rows:
        _require(row["authorized_for_execution"] is False and row["plan_valid"] is True
                 and row["simulation_executed"] is True and not row["plan_violations"]
                 and row["constraint_violations"] == 0 and row["solver_status"] in ("OPTIMAL", "FEASIBLE"),
                 "invalid or executable proposal")
        _require(row["scenario_id"] == scenario.id and row["seed"] == config.seed
                 and row["forecast_hash"] == scenario.fingerprint
                 and row["commitments_hash"] == _digest(forecast["orders"])
                 and row["realizations_hash"] == realization_hash, "unpaired inputs")
        _require(all(isfinite(row[k]) and row[k] >= 0 for k in TIMES), "invalid latency")
        known = _knowledge(bundle, row)
        _require(validate_allocations(known, row["allocations"]).valid, "allocation violation")
        arrivals = [a for a in row["allocations"] if a["order_id"] not in blocked
                    and available.get(a["supply_id"], 3) <= a["dispatch_bucket"]]
        _require(Counter(map(_digest, arrivals)) == Counter(map(_digest, row["realized_deliveries"])),
                 "delivery mismatch")
        segments[row["strategy"]] = _score(scenario, truth, arrivals, row)
    return segments


def _run(index):
    family, bundle, config = trial(index)
    report = compare(bundle.scenario, bundle.truth, bundle.questions, bundle.responses,
                     budget=2, seed=config.seed, simulation_config=config)
    segments = verify(bundle, config, report)
    decisions = [{k: v for k, v in row.items() if k not in TIMES} for row in report["rows"]]
    digest = _digest({**report, "rows": decisions})
    return family, report, segments, digest


def paired(losses, candidate):
    differences = [b - c for b, c in zip(losses, candidate, strict=True)]
    nonzero = [d for d, b in zip(differences, losses) if b]
    zero = [d for d, b in zip(differences, losses) if not b]
    return {
        "better": sum(d > 0 for d in differences), "ties": differences.count(0),
        "worse": sum(d < 0 for d in differences), "mean_reduction": mean(differences),
        "nonzero_pairs": len(nonzero),
        "relative_reduction": sum(nonzero) / sum(losses) if nonzero else None,
        "zero_pairs": len(zero), "zero_baseline_total_reduction": sum(zero),
    }


def interval(groups):
    rng = random.Random(7)
    n = sum(map(len, groups.values()))
    means = sorted(sum(sum(rng.choices(g, k=len(g))) for g in groups.values()) / n
                   for _ in range(2000))
    return [means[49], means[1949]]


def latency(values):
    return {"median": median(values), "p95": sorted(values)[ceil(.95 * len(values)) - 1]}


def summarize(trials):
    rows = [row for _, report, _, _ in trials for row in report["rows"]]
    strategies = aggregate(rows)
    losses = defaultdict(list)
    met = defaultdict(lambda: defaultdict(list))
    groups = defaultdict(list)
    for family, report, segments, _ in trials:
        for row in report["rows"]:
            name = row["strategy"]
            losses[name].append(row["evaluation"]["weighted_unmet_minimum"])
            for priority, satisfied in segments[name]:
                met[name][priority].append(satisfied)
        groups[family].append(losses["recorded_optimizer"][-1] - losses["flexsetu"][-1])
    for name, stats in strategies.items():
        subset = [r for r in rows if r["strategy"] == name]
        stats["latency_seconds"] = {key: latency([r[key] for r in subset]) for key in TIMES}
        stats["minimum_by_priority"] = {str(k): dict(met=sum(v), total=len(v))
                                        for k, v in met[name].items()}
        stats["vs_recorded"] = paired(losses["recorded_optimizer"], losses[name])
        if name in TARGETING:
            stats["attempts"] = sum(r["contacts"] for r in subset)
            stats["refused"] = sum(c["refused"] for r in subset for c in r["contacts_detail"])
            stats["net_reduction"] = (sum(losses["recorded_optimizer"]) - sum(losses[name])
                                      - sum(r["contact_cost"] for r in subset))
    return {
        "instances": len(trials), "paired_decision_sha256": _digest([t[3] for t in trials]),
        "strategies": strategies, "mean_reduction_interval_95": interval(groups),
        "mean_reduction_by_family": {k: mean(v) for k, v in groups.items()},
        "flexsetu_vs": {name: paired(values, losses["flexsetu"]) for name, values in losses.items()
                       if name != "flexsetu"},
    }


def replay_scores(rows):
    def score(items):
        quantities = [r for r in items if "value" in r["expected"]]
        return dict(records=len(items), exact=sum(r["observed"] == r["expected"] for r in items),
                    action_matches=sum(r["observed"]["action"] == r["expected"]["action"] for r in items),
                    applicable_quantities=len(quantities),
                    quantity_matches=sum(r["observed"].get("value") == r["expected"]["value"]
                                         for r in quantities))

    scores = score(rows)
    scores["by_language"] = {lang: score([r for r in rows if r["language"] == lang])
                             for lang in sorted({r["language"] for r in rows})}
    scores["failures"] = [r["id"] for r in rows if r["observed"] != r["expected"]]
    scores["passed"] = (len(set(r["id"] for r in rows)) == scores["exact"] == len(rows) == 36
                        and scores["applicable_quantities"] == 18 and len(scores["by_language"]) == 6)
    return scores


def workflow_scores(rows):
    cases = []
    for r in rows:
        verified = r.get("durable_evidence", {}).get("verified_revisions")
        ok = (r["expected_outcome_observed"] and r["isolated_schema_removed"]
              and r["original_orders_unchanged"] and not r["constraint_violations"]
              and r["actual_delivered_units"] == 0 and not r["real_customer_consent_established"]
              and verified == (3 if r["commit"]["committed"] else 0))
        cases.append(dict(case=r["case"], state=r.get("state"), verified_revisions=verified,
                          passed=ok, elapsed_seconds=r.get("elapsed_seconds"),
                          violations=r.get("constraint_violations", [r.get("error")])))
    passed = sum(r["passed"] for r in cases)
    return {"cases": cases, "successful_tasks": passed, "attempted": len(rows),
            "passed": tuple(r["case"] for r in rows) == CASES and passed == len(CASES),
            "latency_seconds": latency([r["elapsed_seconds"] for r in cases]) if passed == len(CASES)
            else None}


def _write_trials(output, trials):
    with (output / "runs.csv").open("x", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        fields = ("strategy", "solver_status", "outcome", "contacts", "contact_cost")
        metrics = ("weighted_unmet_minimum", "customer_minima_satisfied", "original_on_time_unit_fill",
                   "hypothetical_revised_on_time_unit_fill", "remaining_unfulfilled_demand",
                   "recovery_cost", "split_shipments")
        writer.writerow(["seed", "family", *fields, *metrics, "reduction_vs_recorded"])
        for family, report, _, _ in trials:
            for row in report["rows"]:
                writer.writerow([row["seed"], family, *(row[k] for k in fields),
                                 *(row["evaluation"][k] for k in metrics),
                                 row["weighted_unmet_reduction_vs_recorded"]])
    # Keep verbose per-policy evidence local. Publish only compact aggregate and paired rows.
    with (output / "trials.jsonl").open("x", encoding="utf-8") as fp:
        for family, report, _, digest in trials:
            fp.write(json.dumps(dict(family=family, decision_sha256=digest, **report),
                                sort_keys=True, allow_nan=False) + "\n")


def qualify(database_url: str, output: Path):
    _require(validate_mode() == "offline" and database_url, "offline test database required")
    _test_database(database_url)
    output.mkdir(parents=True, exist_ok=False)
    workflows = workflow_scores(evaluate_workflows(database_url)["cases"])
    replay = replay_scores(evaluate_replay()["cases"])
    trials, failures = [], []
    for index in range(COUNT):
        try:
            first = _run(index)
            _require(first[3] == _run(index)[3], "decision replay mismatch")
            trials.append(first)
        except EvidenceMismatch as error:
            failures.append({"seed": START + index, "check": str(error)})
        except Exception as error:
            # Never copy arbitrary exception messages or inputs into published artifacts.
            failures.append({"seed": START + index, "error_type": type(error).__name__})
    summary = {
        "version": __version__, "python": platform.python_version(), "ortools": ortools.__version__,
        "simpy": simpy.__version__, "synthetic": True, "mode": "offline",
        "live_model_accuracy": None, "human_time_reduction": None, "live_voice_latency": None,
        "external_inference_calls": 0, "workflow": workflows, "text_replay": replay,
        "attempted_pairs": COUNT, "repeat_verified": len(trials), "failures": failures,
        "benchmark": summarize(trials) if not failures else None,
        "passed": not failures and workflows["passed"] and replay["passed"],
    }
    _write_trials(output, trials)
    (output / "summary.json").write_text(json.dumps(summary, sort_keys=True, allow_nan=False,
                                                   indent=2) + "\n", encoding="utf-8")
    return {k: summary[k] for k in ("passed", "attempted_pairs", "repeat_verified", "failures")} | {
        "workflow_tasks": workflows["successful_tasks"], "exact_text_records": replay["exact"]}
