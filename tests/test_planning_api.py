"""Calculation routes enforce workload bounds and preserve proposal boundaries."""
import asyncio
from copy import deepcopy
import json

from fastapi.testclient import TestClient
import pytest

from flexsetu.demo import demo_bundle
from flexsetu.main import create_app
from flexsetu.planning_api import CalculationBodyLimit, _slots


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.delenv("FLEXSETU_DATABASE_URL",raising=False)
    with TestClient(create_app()) as value:
        yield value


def test_demo_plan_simulation_and_explanations(client):
    scenario=client.get("/v1/planning/demo").json()
    assert scenario["id"]=="shortage_001" and scenario["hypothetical"]=={}
    assert all(order["recorded"] is None for order in scenario["orders"])
    result=client.post("/v1/planning/plans",json={"scenario":scenario})
    assert result.status_code==200
    plan=result.json()
    assert plan["solver"]["status"]=="OPTIMAL" and plan["validation"]["valid"]
    assert not plan["authorized_for_execution"] and plan["reasons"] and plan["risks"]
    assert sum(row["quantity"] for row in plan["allocations"])==100
    assert sum(row["quantity"] for row in plan["allocations"] if row["arrival_bucket"]==0)==60
    simulation=client.post("/v1/planning/simulations",json={"plan":plan,"config":{"seed":17}})
    assert simulation.status_code==200
    data=simulation.json()
    assert data["valid"] and data["constraint_violations"]==[]
    assert data["metrics"]["original_on_time_unit_fill"]==0.6
    assert not data["authorized_for_execution"]


@pytest.mark.parametrize("strategy",["fcfs","priority"])
def test_baseline_routes_are_real_calculations(client,strategy):
    result=client.post("/v1/planning/plans",json={"scenario":demo_bundle().scenario.model_dump(mode="json"),"strategy":strategy})
    assert result.status_code==200
    assert result.json()["strategy"]==strategy and result.json()["validation"]["valid"]


def test_ranking_and_fair_demo_comparison(client):
    bundle=demo_bundle()
    request={"scenario":bundle.scenario.model_dump(mode="json"),
             "questions":[q.model_dump(mode="json") for q in bundle.questions]}
    ranked=client.post("/v1/planning/questions",json=request)
    assert ranked.status_code==200 and len(ranked.json())==3
    assert all(row["rankable"] for row in ranked.json())
    response=client.post("/v1/planning/compare",json={"budget":3,"seed":17})
    assert response.status_code==200
    rows={row["strategy"]:row for row in response.json()["rows"]}
    assert len(rows)==7 and rows["flexsetu"]["evaluation"]["customer_minima_satisfied"]==3
    assert rows["fcfs"]["evaluation"]["customer_minima_satisfied"]==2
    assert len({row["forecast_hash"] for row in rows.values()})==1
    assert len({row["realizations_hash"] for row in rows.values()})==1
    assert all(not row["authorized_for_execution"] for row in rows.values())


@pytest.mark.parametrize("resource",["orders","inventory","reservations","consents","approvals","commitments"])
def test_no_public_mutation_surface(client,resource):
    assert client.post("/v1/"+resource,json={}).status_code in (404,405)


@pytest.mark.parametrize("dimension",["orders","supply","routes","buckets"])
def test_http_computation_dimension_limits(client,dimension):
    scenario=demo_bundle().scenario.model_dump(mode="json")
    limit={"orders":11,"supply":21,"routes":9,"buckets":9}[dimension]
    if dimension=="buckets":
        scenario["buckets"]=[f"2026-12-{day:02d}T18:00:00Z" for day in range(1,limit+1)]
        for route in scenario["routes"]: route["capacity"]=[100000]*limit
    else:
        base=deepcopy(scenario[dimension][0])
        scenario[dimension]=[{**base,"id":f"item-{i}"} for i in range(limit)]
    response=client.post("/v1/planning/plans",json={"scenario":scenario})
    assert response.status_code==422


def test_contextual_question_and_stale_plan_rejection(client):
    bundle=demo_bundle()
    question=bundle.questions[0].model_dump(mode="json"); question["order_id"]="missing"
    response=client.post("/v1/planning/questions",json={"scenario":bundle.scenario.model_dump(mode="json"),"questions":[question]})
    assert response.status_code==422
    assert response.json()["detail"]=="Invalid calculation input or planning limit exceeded."
    plan=client.post("/v1/planning/plans",json={"scenario":bundle.scenario.model_dump(mode="json")}).json()
    plan["allocations"][0]["quantity"]=100000
    assert client.post("/v1/planning/simulations",json={"plan":plan}).status_code==422
    plan["input_hash"]="wrong"
    assert client.post("/v1/planning/simulations",json={"plan":plan}).status_code==422


def test_request_budgets_and_unknown_fields(client):
    for request in ({"budget":4},{"budget":True},{"seed":-1},{"approve":True}):
        assert client.post("/v1/planning/compare",json=request).status_code==422
    request={"scenario":demo_bundle().scenario.model_dump(mode="json"),"questions":[]}
    request["questions"]=[demo_bundle().questions[0].model_dump(mode="json")]*6
    assert client.post("/v1/planning/questions",json=request).status_code==422


@pytest.mark.parametrize("value",[float("nan"),float("inf"),-float("inf"),-1])
def test_nonfinite_or_negative_solver_latency_is_rejected(client,value):
    scenario=demo_bundle().scenario.model_dump(mode="json")
    plan=client.post("/v1/planning/plans",json={"scenario":scenario}).json()
    plan["solver"]["elapsed_seconds"]=value
    response=client.post("/v1/planning/simulations",content=json.dumps({"plan":plan},allow_nan=True),
                         headers={"content-type":"application/json"})
    assert response.status_code==422
    assert "NaN" not in response.text and "Infinity" not in response.text


def test_nonfinite_solver_bound_is_rejected(client):
    scenario=demo_bundle().scenario.model_dump(mode="json")
    plan=client.post("/v1/planning/plans",json={"scenario":scenario}).json()
    plan["solver"]["stages"][0]["best_bound"]=float("nan")
    response=client.post("/v1/planning/simulations",content=json.dumps({"plan":plan},allow_nan=True),
                         headers={"content-type":"application/json"})
    assert response.status_code==422 and "NaN" not in response.text


@pytest.mark.parametrize("raw",['{"budget":NaN}','{"budget":1e1000}',
    '{"budget":true,"private_note":"synthetic-sensitive-input"}'])
def test_invalid_json_numbers_and_unknown_fields_do_not_echo_input(client,raw):
    response=client.post("/v1/planning/compare",content=raw,headers={"content-type":"application/json"})
    assert response.status_code==422
    assert "NaN" not in response.text and "Infinity" not in response.text
    assert "synthetic-sensitive-input" not in response.text


def test_request_body_limit_and_saturation(client):
    response=client.post("/v1/planning/plans",content=b" "*262145,headers={"content-type":"application/json"})
    assert response.status_code==413
    assert _slots.acquire(blocking=False) and _slots.acquire(blocking=False)
    try:
        response=client.post("/v1/planning/plans",json={"scenario":demo_bundle().scenario.model_dump(mode="json")})
        assert response.status_code==429
    finally:
        _slots.release(); _slots.release()
    assert client.post("/v1/planning/compare",json={"budget":0}).status_code==200


def test_chunked_body_limit_before_parsing():
    sent=[]
    messages=iter([{"type":"http.request","body":b" "*150000,"more_body":True},
                   {"type":"http.request","body":b" "*150000,"more_body":False}])
    async def receive(): return next(messages)
    async def send(message): sent.append(message)
    async def downstream(scope,receive,send): pytest.fail("Oversized body reached FastAPI")
    asyncio.run(CalculationBodyLimit(downstream)({"type":"http","method":"POST","path":"/v1/planning/plans"},receive,send))
    assert sent[0]["status"]==413


@pytest.mark.parametrize("body",['{"budget":0,"budget":3}',"["*2000+"0"+"]"*2000])
def test_duplicate_or_deep_json_fails_closed(client,body):
    assert client.post("/v1/planning/compare",content=body,
        headers={"content-type":"application/json"}).status_code==422


def test_snapshot_requires_configured_database(client):
    response=client.post("/v1/planning/snapshot",json={"buckets":["2026-12-01T18:00:00Z"]})
    assert response.status_code==503


def test_benchmark_summary_reports_only_available_evidence(client):
    response=client.get("/v1/planning/benchmarks")
    assert response.status_code==200
    assert response.json()["scenario_count"]==100
    assert response.json()["run_count"]==700


@pytest.mark.postgres
def test_snapshot_calculation_preserves_database_records(seeded_db):
    with seeded_db.connect() as connection:
        before=connection.execute("SELECT * FROM orders ORDER BY id").fetchall()
        inventory=connection.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall()
        audits=connection.execute("SELECT count(*) AS n FROM audit_events").fetchone()["n"]
    with TestClient(create_app(database=seeded_db)) as client:
        response=client.post("/v1/planning/snapshot",json={"incident_id":"INC-SHORTAGE-001",
            "buckets":["2026-12-01T18:00:00Z","2026-12-02T18:00:00Z"]})
        assert response.status_code==200
        assert client.post("/v1/planning/plans",json={"scenario":response.json()}).status_code==200
        assert client.post("/v1/planning/snapshot",json={"incident_id":"missing",
            "buckets":["2026-12-01T18:00:00Z"]}).status_code==404
    with seeded_db.connect() as connection:
        assert connection.execute("SELECT * FROM orders ORDER BY id").fetchall()==before
        assert connection.execute("SELECT * FROM inventory ORDER BY sku_id,warehouse_id").fetchall()==inventory
        assert connection.execute("SELECT count(*) AS n FROM audit_events").fetchone()["n"]==audits
        assert connection.execute("SELECT count(*) AS n FROM consents").fetchone()["n"]==0
