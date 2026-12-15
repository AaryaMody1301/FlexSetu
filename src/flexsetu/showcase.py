"""Short, offline walkthrough of the synthetic incident using the packaged engines."""
import json
import os
import sys

from flexsetu import __version__
from flexsetu.config import validate_mode
from flexsetu.demo import demo_bundle
from flexsetu.planning import RecoveryPlan
from flexsetu.simulation import SimulationConfig, simulate
from flexsetu.strategies import baseline
from flexsetu.voice_cli import demo
from flexsetu.voice_protocol import SessionConfirmation


def _arrivals(plan, *, cancelled=False):
    # simulate independently revalidates plan identity, quantities and timing.
    run = simulate(plan, SimulationConfig(cancel_probability_bps=10_000 if cancelled else 0))
    if not run.valid or run.constraint_violations or run.authorized_for_execution:
        raise ValueError("Unsafe simulation")
    metrics = run.metrics
    return {
        "today": {o.id: sum(a.quantity for a in run.deliveries
                            if a.order_id == o.id and a.arrival_bucket == 0)
                  for o in plan.scenario.orders},
        "minimums_met": metrics.customer_minima_satisfied,
        "original_fill": metrics.original_on_time_unit_fill,
        "unfilled": metrics.remaining_unfulfilled_demand,
        "outcome": run.outcome,
        "solver": plan.solver.status,
    }


def walkthrough():
    if validate_mode() != "offline":
        raise ValueError("Showcase requires offline mode")
    scenario = demo_bundle().scenario
    accepted, declined = demo(), demo(refusal=True)
    plan = RecoveryPlan.model_validate(accepted["plan"])
    if (plan.scenario.model_copy(update={"hypothetical": {}, "config": scenario.config}) != scenario
            or accepted["outcome"] != "PROPOSAL_READY"
            or declined["outcome"] != "ESCALATED"
            or declined["plan"]["scenario"]["hypothetical"]
            or len(declined["conversations"]) != 1
            or declined["conversations"][0]["state"] != "REFUSED"
            or declined["conversations"][0]["confirmations"]
            or any(r["authorized_for_execution"] or r["gemini_requests"]
                   or not r["original_records_unchanged"] for r in (accepted, declined))):
        raise ValueError("Unexpected replay state")
    answers = {}
    for turn in accepted["conversations"]:
        if len(turn["confirmations"]) != 1:
            raise ValueError("Missing session confirmation")
        record = SessionConfirmation.model_validate(turn["confirmations"][0])
        if (not turn["readback"] or record.terms.digest != record.proposal_hash
                or record.customer_id != turn["customer_id"] or record.order_id in answers
                or record.order_id != record.terms.order_id
                or record.terms.snapshot_id != scenario.snapshot_id
                or record.order_id not in plan.scenario.hypothetical
                or plan.scenario.hypothetical[record.order_id].minimum != record.terms.minimum):
            raise ValueError("Session read-back mismatch")
        answers[record.order_id] = plan.scenario.hypothetical[record.order_id].minimum
    if set(answers) != {"A", "B"} or set(plan.scenario.hypothetical) != set(answers):
        raise ValueError("Unexpected session scope")
    # Give both strategies the same proposal inputs. The cancellation occurs
    # after planning, so reuse the original proposal without re-solving it.
    return {
        "version": __version__, "mode": "offline_scripted_replay", "synthetic": True,
        "incident": scenario.id, "fixture_hash": scenario.fingerprint,
        "ordered": sum(o.quantity for o in scenario.orders),
        "customer_count": len(scenario.orders), "session_minimums": answers,
        "fcfs": _arrivals(baseline(plan.scenario)), "proposal": _arrivals(plan),
        "truck_cancelled": _arrivals(plan, cancelled=True), "refusal": declined["outcome"],
        "gemini_requests": 0, "authenticated_consent": False, "authorized_for_execution": False,
    }


def display(report):
    print(f"FlexSetu {report['version']} | Synthetic, offline text replay | {report['ordered']} ordered")
    print("Session minimums after scripted read-back:", report["session_minimums"])
    for key, name in (("fcfs", "First come"), ("proposal", "FlexSetu"), ("truck_cancelled", "Truck cancelled")):
        r = report[key]
        allocation = " ".join(f"{k}={v}" for k, v in r["today"].items())
        print(f"{name:16} {allocation:16} {r['minimums_met']}/{report['customer_count']} minimums"
              f"  {r['original_fill']:.0%} original fill  {r['unfilled']} unfilled  {r['outcome']}")
    print(f"Separate refusal: {report['refusal']}. No session confirmation.")
    print("Modeled arrivals only. No Gemini calls, durable consent, approval or execution.")


def run(args):
    from flexsetu.workspace import installed

    if args.serve and os.getenv("FLEXSETU_DATABASE_URL"):
        print("Unset FLEXSETU_DATABASE_URL before serving the offline showcase.", file=sys.stderr)
        return 2
    if args.serve and not installed():
        print("Workspace missing. Build the frontend or install the judge kit.", file=sys.stderr)
        return 2
    report = walkthrough()
    if args.json:
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    else:
        display(report)
    if args.serve:
        import uvicorn

        print("Open http://127.0.0.1:8765/ or /voice. Stop with Ctrl+C.", flush=True)
        uvicorn.run("flexsetu.main:app", host="127.0.0.1", port=8765,
                    ws_max_size=16384, ws_max_queue=16, proxy_headers=False, access_log=False,
                    log_level="warning")
    return 0
