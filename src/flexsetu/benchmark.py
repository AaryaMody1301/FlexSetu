"""Paired synthetic experiments; held-out preferences never enter baseline inputs."""
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import csv
import json
from pathlib import Path
import platform
import random
import statistics
from time import perf_counter

from flexsetu import __version__
from flexsetu.demo import DemoBundle
from flexsetu.planning import PlanningOrder, Preference, Route, Scenario, SupplyLot, checked_scenario

STRATEGIES = ("fcfs", "priority", "recorded_optimizer", "flexsetu", "random_targeting",
              "priority_targeting", "oracle_idealized")


def _plain(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    return value


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def compare(scenario: Scenario, truth: dict[str, Preference], questions: tuple = (),
            responses: dict | None = None, *, budget: int = 3, seed: int = 0,
            simulation_config=None) -> dict:
    """Compare seven policies using one forecast, evaluation truth and realization.

    `truth` is accessed only by the evaluator, oracle and simulated answer callback.
    Public question distributions must be created independently of held-out truth.
    """
    from flexsetu.negotiation import elicit
    from flexsetu.optimizer import solve
    from flexsetu.simulation import SimulationConfig, evaluate_metrics, simulate
    from flexsetu.strategies import baseline

    scenario = checked_scenario(scenario)
    if scenario.hypothetical:
        raise ValueError("comparison requires a common recorded-information starting scenario")
    if type(budget) is not int or not 0 <= budget <= 5:
        raise ValueError("contact budget must be an integer from zero through five")
    if type(seed) is not int or not 0 <= seed <= 2147483647:
        raise ValueError("seed must be a bounded nonnegative integer")
    if set(truth) != {order.id for order in scenario.orders}:
        raise ValueError("evaluation truth must cover exactly the compared orders")
    truth = {key: Preference.model_validate(_plain(value)) for key, value in truth.items()}
    # Validate oracle information independently before calculating any strategy.
    oracle = Scenario.model_validate({**scenario.model_dump(), "hypothetical": truth})
    config = simulation_config or SimulationConfig(seed=seed)
    config = SimulationConfig.model_validate({**config.model_dump(), "seed": seed})
    plans = {}
    contacts = {}
    contact_costs = {}
    stop_reasons = {}
    policy_seconds = {}
    for strategy in STRATEGIES:
        started = perf_counter()
        if strategy in ("fcfs", "priority"):
            plan = baseline(scenario, strategy)
        elif strategy == "recorded_optimizer":
            plan = solve(scenario)
        elif strategy == "oracle_idealized":
            plan = solve(oracle)
        else:
            policy = {"flexsetu": "intelligent", "random_targeting": "random",
                      "priority_targeting": "priority"}[strategy]
            result = elicit(scenario, questions, responses or {}, budget=budget,
                            max_per_customer=2, policy=policy, seed=seed)
            plan = result.plan
            contacts[strategy] = tuple(result.contacts)
            stop_reasons[strategy] = result.stop_reason
            contact_costs[strategy] = result.contact_cost
        plans[strategy] = plan
        policy_seconds[strategy] = perf_counter()-started

    # Realized changes supersede the evaluation labels in event order. Keep
    # the initial truth (including the oracle's inputs) separate from scoring.
    final_truth = dict(truth)
    for change in sorted(config.requirement_changes, key=lambda item: item.at_bucket):
        final_truth[change.order_id] = change.preference
    rows = []
    recorded_hash = scenario.fingerprint
    for strategy, plan in plans.items():
        has_solution = plan.validation.valid and plan.solver.status in ("OPTIMAL","FEASIBLE")
        simulation = simulate(plan, config) if has_solution else None
        deliveries = simulation.deliveries if simulation else ()
        metrics = _plain(evaluate_metrics(plan.scenario, deliveries, final_truth))
        contact_count = len(contacts.get(strategy, ()))
        row = {
            "scenario_id": scenario.id, "seed": seed, "strategy": strategy,
            "forecast_hash": recorded_hash, "plan_input_hash": plan.input_hash,
            "solver_status": plan.solver.status,
            "solver_version": plan.solver.version,
            "solver_stages": [stage.model_dump(mode="json") for stage in plan.solver.stages],
            "plan_objectives": plan.objectives,
            "solver_seconds": plan.solver.elapsed_seconds,
            "policy_seconds": policy_seconds[strategy],
            "simulation_seconds": simulation.simulation_seconds if simulation else None,
            "simulation_executed": simulation is not None,
            "realizations_hash": simulation.realizations_hash if simulation else None,
            "commitments_hash": _digest([order.model_dump(mode="json") for order in scenario.orders]),
            "plan_valid": plan.validation.valid,
            "plan_violations": list(plan.validation.violations),
            "constraint_violations": len(simulation.constraint_violations) if simulation else 0,
            "outcome": ("RECOVERED" if simulation and simulation.valid and
                        metrics["remaining_unfulfilled_demand"]==0 and metrics["weighted_unmet_minimum"]==0
                        else "ESCALATED"),
            "contacts": contact_count, "contact_cost": contact_costs.get(strategy, 0),
            "stop_reason": stop_reasons.get(strategy, "no_elicitation"),
            "evaluation": metrics,
            "allocations": [_plain(allocation) for allocation in plan.allocations],
            "realized_deliveries": [_plain(allocation) for allocation in deliveries],
            "contacts_detail": [_plain(contact) for contact in contacts.get(strategy, ())],
            "final_hypothetical": {key:value.model_dump(mode="json")
                                   for key,value in plan.scenario.hypothetical.items()},
            "authorized_for_execution": False,
        }
        rows.append(row)
    baseline_unmet = rows[0]["evaluation"]["weighted_unmet_minimum"]
    recorded_unmet = rows[2]["evaluation"]["weighted_unmet_minimum"]
    for row in rows:
        unmet = row["evaluation"]["weighted_unmet_minimum"]
        row["weighted_unmet_reduction_vs_fcfs"] = baseline_unmet-unmet
        row["relative_reduction_vs_fcfs"] = (baseline_unmet-unmet)/baseline_unmet if baseline_unmet else None
        row["weighted_unmet_reduction_vs_recorded"] = recorded_unmet-unmet
        row["relative_reduction_vs_recorded"] = (recorded_unmet-unmet)/recorded_unmet if recorded_unmet else None
        row["benefit_per_contact"] = ((recorded_unmet-unmet)/row["contacts"] if row["contacts"] else None)
    return {
        "scenario": scenario.model_dump(mode="json"),
        "evaluation_truth": {key: value.model_dump(mode="json") for key,value in truth.items()},
        "simulation_config": config.model_dump(mode="json"),
        "contact_budget": budget, "rows": rows,
        "oracle_label": "Idealized complete synthetic preference information; no general objective bound claimed.",
    }


def corpus_instance(index: int, seed: int) -> tuple[DemoBundle, str]:
    """Ten declared families, with random quantities and preferences frozen by seed."""
    from flexsetu.negotiation import Question, QuestionOutcome

    rng = random.Random(seed)
    category = ("zero_inventory", "full_inventory", "partial_shortage", "insufficient_replenishment",
                "supplier_delay", "supplier_cancellation", "uncertain_supply", "multiple_resources",
                "transport_limit", "no_flexibility_benefit")[index % 10]
    start = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)
    buckets = tuple(start+timedelta(days=day) for day in range(3))
    orders = tuple(PlanningOrder(
        id=letter, customer_id=f"customer-{letter}", sku="SKU-2" if category=="multiple_resources" and letter=="C" else "SKU-1",
        warehouse="WH-2" if category=="multiple_resources" and letter=="B" else "WH-1",
        quantity=rng.randint(10,40), original_due_at=start,
        created_at=start-timedelta(hours=1)+timedelta(seconds=position),
        priority=rng.randint(1,3),
    ) for position,letter in enumerate("ABC"))
    supply = []
    keys = sorted({(order.sku,order.warehouse) for order in orders})
    for position,(sku,warehouse) in enumerate(keys):
        total = sum(order.quantity for order in orders if (order.sku,order.warehouse)==(sku,warehouse))
        initial = (0 if category=="zero_inventory" else total if category in
                   ("full_inventory","transport_limit") else rng.randint(total//4,3*total//4))
        supply.append(SupplyLot(id=f"on-hand-{position}", sku=sku, warehouse=warehouse,
                                quantity=initial, available_bucket=0, status="ON_HAND"))
        replenishment = max(0,total-initial)
        if category in ("zero_inventory","insufficient_replenishment"):
            replenishment //= 3
        supply.append(SupplyLot(id=f"incoming-{position}", sku=sku, warehouse=warehouse,
                                quantity=replenishment,available_bucket=1,
                                status="UNCERTAIN" if category=="uncertain_supply" else "CONFIRMED"))
    routes = tuple(Route(id=f"local-{warehouse}",origin=warehouse,destination=warehouse,
                         capacity=((sum(order.quantity for order in orders)//4,)*3 if category=="transport_limit"
                                   else (100_000,)*3),
                         unit_cost=1,shipment_cost=2)
                   for warehouse in sorted({order.warehouse for order in orders}))
    if category=="multiple_resources":
        orders=tuple(order.model_copy(update={"recorded":Preference(minimum=order.quantity//2,max_delay=2)})
                     if order.id=="A" else order for order in orders)
    scenario = Scenario(
        id=f"corpus-{index:03d}", snapshot_id=f"synthetic-{seed}",
        source_versions={"generator":"paired-corpus-v1","seed":seed},
        buckets=buckets,orders=orders,supply=tuple(supply),routes=routes,
        assumptions=("Synthetic uncalibrated answer distributions; no production customer data.",
                     "Partial allocations and splits are proposal conventions, not consent.",
                     "Disruptions are drawn after planning using paired per-lot seeds.",),
    )
    truth = {}
    questions = []
    responses = {}
    for order in orders:
        minimum = (order.recorded.minimum if order.recorded else order.quantity if category=="no_flexibility_benefit" else
                   rng.choice((order.quantity//3,order.quantity//2,order.quantity)))
        truth[order.id] = Preference(minimum=minimum,max_delay=2)
        question = Question(id=f"minimum-{order.id}",order_id=order.id,kind="minimum",
                            outcomes=(QuestionOutcome(weight=1,value=order.quantity//3),
                                      QuestionOutcome(weight=1,value=order.quantity//2),
                                      QuestionOutcome(weight=1,value=None)),contact_cost=0)
        questions.append(question)
        responses[question.id] = None if minimum==order.quantity else minimum
    return DemoBundle(scenario,truth,tuple(questions),responses),category


def aggregate(rows: list[dict]) -> dict:
    """Arithmetic means plus population spread; no selected-case improvement claims."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["strategy"]].append(row)
    report = {}
    for strategy, values in grouped.items():
        numeric = defaultdict(list)
        for row in values:
            for key,value in {**row["evaluation"], **{k:row[k] for k in (
                "contacts","contact_cost","solver_seconds","simulation_seconds","policy_seconds",
                "constraint_violations","weighted_unmet_reduction_vs_fcfs",
                "weighted_unmet_reduction_vs_recorded","relative_reduction_vs_fcfs",
                "relative_reduction_vs_recorded","benefit_per_contact")}}.items():
                if type(value) in (int,float):
                    numeric[key].append(value)
        report[strategy] = {
            "instances":len(values),
            "solver_statuses":dict(Counter(row["solver_status"] for row in values)),
            "outcomes":dict(Counter(row["outcome"] for row in values)),
            "invalid_plans":sum(not row["plan_valid"] for row in values),
            "metrics":{key:{"n":len(samples),"mean":statistics.mean(samples),
                            "stdev":statistics.pstdev(samples),"min":min(samples),"max":max(samples)}
                       for key,samples in sorted(numeric.items())},
        }
    return report


def run_benchmark(count: int = 100, seed: int = 20261202) -> dict:
    import ortools
    import simpy
    from flexsetu.simulation import SimulationConfig

    if type(count) is not int or not 1<=count<=200:
        raise ValueError("benchmark count must be an integer from one through 200")
    if type(seed) is not int or not 0<=seed<=2147483447:
        raise ValueError("benchmark seed must allow 200 consecutive bounded seeds")
    started = perf_counter()
    instances = []
    for index in range(count):
        bundle,category = corpus_instance(index,seed+index)
        config = SimulationConfig(
            seed=seed+index,
            delay_probability_bps=10_000 if category=="supplier_delay" else 0,
            cancel_probability_bps=10_000 if category=="supplier_cancellation" else 0,
            max_delay_buckets=1,
        )
        result = compare(bundle.scenario,bundle.truth,bundle.questions,bundle.responses,
                         budget=2,seed=seed+index,simulation_config=config)
        result["category"] = category
        instances.append(result)
    rows = [row for result in instances for row in result["rows"]]
    return {
        "schema_version":"flexsetu-benchmark-v1", "application_version":__version__,
        "python_version":platform.python_version(),"seed":seed,
        "solver_version":ortools.__version__,"simulation_version":simpy.__version__,
        "scenario_count":count,"strategy_count":len(STRATEGIES),"run_count":len(rows),
        "elapsed_seconds":perf_counter()-started,
        "methodology":{
            "corpus":"paired-corpus-v1","target_reduction":0.20,
            "target_is_required_outcome":False,"synthetic":True,
            "relative_zero_baseline":"null; report absolute difference instead",
            "information":"Recorded-only baselines; elicitation sees answered questions only; oracle sees complete synthetic preferences.",
            "oracle":"Idealized information reference, not claimed to bound all objectives or realized disruptions.",
            "contact_budget":2,"max_contacts_per_customer":2,
            "human_time_or_financial_savings_measured":False,
        },
        "aggregate":aggregate(rows),"instances":instances,
        "failure_cases":[{"scenario_id":row["scenario_id"],"strategy":row["strategy"],
                          "solver_status":row["solver_status"],"plan_valid":row["plan_valid"],
                          "constraint_violations":row["constraint_violations"]}
                         for row in rows if not row["plan_valid"] or row["constraint_violations"] or
                         row["solver_status"] not in ("OPTIMAL","FEASIBLE")],
    }


def write_reports(report: dict, directory: str | Path) -> tuple[Path,Path]:
    directory = Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    json_path,csv_path = directory/"benchmark.json",directory/"benchmark.csv"
    json_path.write_text(json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n",encoding="utf-8")
    flattened = []
    for instance in report["instances"]:
        for row in instance["rows"]:
            flattened.append({**{key:value for key,value in row.items()
                                 if value is None or type(value) in (str,int,float,bool)},
                              "category":instance.get("category","demonstration"),
                              **row["evaluation"]})
    fields = sorted({key for row in flattened for key in row})
    with csv_path.open("w",encoding="utf-8",newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=fields,lineterminator="\n")
        writer.writeheader()
        writer.writerows(flattened)
    return json_path,csv_path
