"""Fair paired comparisons and reproducible machine evidence, without PostgreSQL."""
import csv
import json

import pytest

from flexsetu.benchmark import STRATEGIES, compare, corpus_instance, run_benchmark, write_reports
from flexsetu.demo import demo_bundle
from flexsetu.planning import Preference


def _stable(report):
    if isinstance(report,dict):
        return {key:_stable(value) for key,value in report.items() if not key.endswith("seconds")}
    if isinstance(report,list):
        return [_stable(value) for value in report]
    return report


def test_solver_independently_reproduces_demo_minima_without_original_fill_gain():
    bundle=demo_bundle()
    before=bundle.scenario.fingerprint
    result=compare(bundle.scenario,bundle.truth,bundle.questions,bundle.responses)
    rows={row["strategy"]:row for row in result["rows"]}
    assert rows["fcfs"]["evaluation"]["customer_minima_satisfied"]==2
    assert rows["flexsetu"]["evaluation"]["customer_minima_satisfied"]==3
    assert rows["oracle_idealized"]["evaluation"]["customer_minima_satisfied"]==3
    assert rows["flexsetu"]["solver_status"]=="OPTIMAL"
    assert rows["flexsetu"]["contacts"]<=3
    assert {row["evaluation"]["original_on_time_unit_fill"] for row in result["rows"]}=={0.6}
    # Compare inputs, exogenous draws and immutable originals, not just aggregate scores.
    for field in ("forecast_hash","commitments_hash","realizations_hash"):
        assert len({row[field] for row in result["rows"]})==1
    assert all(row["plan_valid"] and row["constraint_violations"]==0 for row in result["rows"])
    assert all(row["authorized_for_execution"] is False for row in result["rows"])
    assert bundle.scenario.fingerprint==before
    assert bundle.scenario.hypothetical=={}


def test_held_out_truth_cannot_change_recorded_information_strategy_decisions():
    bundle=demo_bundle()
    first=compare(bundle.scenario,bundle.truth,bundle.questions,bundle.responses,budget=0)
    other_truth={order.id:Preference(minimum=order.remaining,max_delay=1) for order in bundle.scenario.orders}
    other_answers={question.id:next(order.remaining for order in bundle.scenario.orders if order.id==question.order_id)
                   for question in bundle.questions}
    second=compare(bundle.scenario,other_truth,bundle.questions,other_answers,budget=0)
    for left,right in zip(first["rows"],second["rows"]):
        if left["strategy"]!="oracle_idealized":
            assert left["allocations"]==right["allocations"]
            assert left["plan_input_hash"]==right["plan_input_hash"]


def test_no_flexibility_and_impossible_immediate_minima_are_reported():
    for index in (0,9):
        bundle,category=corpus_instance(index,20+index)
        result=compare(bundle.scenario,bundle.truth,bundle.questions,bundle.responses,budget=2)
        losses={row["evaluation"]["weighted_unmet_minimum"] for row in result["rows"]}
        if category=="zero_inventory":
            assert min(losses)>0
            assert all(row["outcome"]=="ESCALATED" for row in result["rows"])
        else:
            informed=[row for row in result["rows"] if row["strategy"] not in ("fcfs","priority")]
            assert len({row["evaluation"]["weighted_unmet_minimum"] for row in informed})==1
            assert result["rows"][3]["weighted_unmet_reduction_vs_recorded"]==0


def test_corpus_includes_resource_and_disruption_variation():
    values=[corpus_instance(i,100+i) for i in range(10)]
    assert len({category for _,category in values})==10
    multi=values[7][0].scenario
    assert len({order.sku for order in multi.orders})==2
    assert len({order.warehouse for order in multi.orders})==2
    assert any(order.recorded for order in multi.orders)
    assert any(lot.status=="UNCERTAIN" for lot in values[6][0].scenario.supply)


def test_json_csv_report_has_paired_seeds_variability_and_zero_baseline_rules(tmp_path):
    report=run_benchmark(count=10,seed=200)
    assert report["scenario_count"]==10
    assert report["run_count"]==70
    assert set(report["aggregate"])==set(STRATEGIES)
    assert report["failure_cases"]==[]
    for result in report["instances"]:
        assert len({row["seed"] for row in result["rows"]})==1
        assert len({row["realizations_hash"] for row in result["rows"]})==1
    full=next(value for value in report["instances"] if value["category"]=="full_inventory")
    assert full["rows"][0]["evaluation"]["weighted_unmet_minimum"]==0
    assert all(row["relative_reduction_vs_fcfs"] is None for row in full["rows"])
    assert report["aggregate"]["fcfs"]["metrics"]["weighted_unmet_minimum"]["stdev"]>=0
    json_path,csv_path=write_reports(report,tmp_path)
    assert json.loads(json_path.read_text())==report
    assert b"\r" not in csv_path.read_bytes()
    with csv_path.open(newline="") as stream:
        rows=list(csv.DictReader(stream))
    assert len(rows)==70
    assert {row["strategy"] for row in rows}==set(STRATEGIES)


def test_fixed_seed_repeats_decisions_metrics_and_contacts():
    assert _stable(run_benchmark(3,400))==_stable(run_benchmark(3,400))


@pytest.mark.parametrize("count,seed",[(0,1),(201,1),(True,1),(1,-1),(1,True),(1,2147483647)])
def test_benchmark_limits_fail_before_computation(count,seed):
    with pytest.raises(ValueError):
        run_benchmark(count,seed)


def test_comparison_rejects_oracle_information_as_common_starting_state():
    bundle=demo_bundle()
    contaminated=bundle.scenario.model_copy(update={"hypothetical":bundle.truth})
    with pytest.raises(ValueError,match="recorded-information"):
        compare(contaminated,bundle.truth)


def test_infeasible_plan_is_reported_without_claiming_an_executed_simulation():
    bundle,_=corpus_instance(0,600)
    orders=tuple(order.model_copy(update={"mandatory_original_units":order.remaining})
                 for order in bundle.scenario.orders)
    scenario=bundle.scenario.model_copy(update={"orders":orders})
    result=compare(scenario,bundle.truth,budget=0)
    assert all(not row["plan_valid"] for row in result["rows"])
    assert all(row["simulation_executed"] is False and row["simulation_seconds"] is None
               for row in result["rows"])
    assert all(row["realized_deliveries"]==[] and row["outcome"]=="ESCALATED"
               for row in result["rows"])
    assert result["rows"][2]["solver_status"]=="INFEASIBLE"


def test_demo_refuses_contradictory_source_fixtures(tmp_path):
    from pathlib import Path
    source=Path(__file__).resolve().parents[1]/"fixtures"
    for filename in ("shortage_001.json","phase1_shortage_001.json"):
        (tmp_path/filename).write_bytes((source/filename).read_bytes())
    data=json.loads((tmp_path/"shortage_001.json").read_text())
    data["available_units_today"]+=1
    (tmp_path/"shortage_001.json").write_text(json.dumps(data))
    with pytest.raises(ValueError,match="disagree"):
        demo_bundle(tmp_path)


def test_post_plan_requirements_change_scoring_only_in_event_order():
    from flexsetu.simulation import SimulationConfig, RequirementChange
    bundle = demo_bundle()
    # FCFS delivers zero C units at bucket zero and all 30 at bucket one.
    changes = tuple(RequirementChange(order_id="C", at_bucket=i,
                    preference=Preference(minimum=30, min_bucket=i, max_delay=1))
                    for i in (1, 0))
    def run(config):
        return compare(bundle.scenario, bundle.truth, budget=0, simulation_config=config)
    before = run(SimulationConfig())
    after = run(SimulationConfig(requirement_changes=changes))
    for a, b in zip(before["rows"], after["rows"], strict=True):
        assert a["plan_input_hash"] == b["plan_input_hash"]
        assert a["allocations"] == b["allocations"]
    assert before["rows"][0]["evaluation"]["weighted_unmet_minimum"] == 30
    assert after["rows"][0]["evaluation"]["weighted_unmet_minimum"] == 0
    assert after["rows"][0]["outcome"] == "RECOVERED"
    assert bundle.truth["C"].min_bucket == 0
