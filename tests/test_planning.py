"""Contract bounds reject unsafe workloads before opening a solver or database."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from flexsetu.planning import Scenario, SolverOutcome, SolverStage, checked_scenario
from flexsetu.snapshot import SnapshotRequest


def payload():
    return dict(id="test",snapshot_id="test-v1",buckets=["2026-12-01T18:00:00Z","2026-12-02T18:00:00Z"],
        orders=[dict(id="A",customer_id="C",sku="S",warehouse="W",quantity=10,
            created_at="2026-12-01T08:00:00Z",original_due_at="2026-12-01T18:00:00Z")],
        supply=[dict(id="stock",sku="S",warehouse="W",quantity=5,available_bucket=0,status="ON_HAND")],
        routes=[dict(id="local",origin="W",destination="W",capacity=[10,10])])


@pytest.mark.parametrize("value",[-1,True,1.5,"10",100001,None])
def test_quantity_strict(value):
    p=payload(); p["orders"][0]["quantity"]=value
    with pytest.raises(ValidationError): Scenario.model_validate(p)


@pytest.mark.parametrize("value",["2026-12-01T18:00:00",0,True,"bad"])
def test_timestamp_strict(value):
    p=payload(); p["buckets"][0]=value
    with pytest.raises(ValidationError): Scenario.model_validate(p)


@pytest.mark.parametrize("change",["duplicate","horizon","capacity","unknown","held","minimum","catalogue","oversize","synthetic"])
def test_link_and_computation_limits(change):
    p=payload()
    if change=="duplicate": p["orders"].append(deepcopy(p["orders"][0]))
    if change=="horizon": p["buckets"][1]="2027-12-01T18:00:00Z"
    if change=="capacity": p["routes"][0]["capacity"]=[10]
    if change=="unknown": p["hypothetical"]={"X":{"minimum":1}}
    if change=="held": p["supply"][0]["reserved_for"]="X"
    if change=="minimum": p["hypothetical"]={"A":{"minimum":11}}
    if change=="catalogue": p["hypothetical"]={"A":{"minimum":1,"substitute_skus":["X"]}}
    if change=="oversize": p["orders"]*=31
    if change=="synthetic": p["synthetic"]=1
    with pytest.raises(ValidationError): Scenario.model_validate(p)


def test_mutated_model_is_revalidated():
    s=Scenario.model_validate(payload()); s.hypothetical["X"]={"minimum":1}
    with pytest.raises(ValidationError): checked_scenario(s)


def test_snapshot_rejects_bad_horizon():
    with pytest.raises(ValidationError): SnapshotRequest(buckets=["2026-12-02T18:00:00Z","2026-12-01T18:00:00Z"])


@pytest.mark.parametrize("value",[float("nan"),float("inf"),-1])
def test_solver_metadata_is_finite_nonnegative(value):
    with pytest.raises(ValidationError): SolverOutcome(status="OPTIMAL",version="test",elapsed_seconds=value)


def test_solver_bound_is_finite():
    with pytest.raises(ValidationError): SolverStage(name="test",status="OPTIMAL",best_bound=float("nan"))
