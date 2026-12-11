"""Real scoped local tool execution, with synthetic pinned identity credentials."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from threading import Event
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from google.auth import crypt, jwt
import psycopg
from psycopg import sql
import pytest

from flexsetu.authorization import provision_principal, revoke_principal
from flexsetu.enterprise_identity import PinnedOidcVerifier, bind_subject, revoke_binding
from flexsetu.enterprise_tools import ToolSession, ALLOWED_TOOLS
from flexsetu.errors import Conflict
from flexsetu.reservations import reserve_stock
from flexsetu.workflow import propose_recovery
from test_workflow import recovery, prepared

ISSUER = "https://synthetic.flexsetu.invalid"
AUDIENCE = "flexsetu-offline-agent"
INCIDENT = "INC-SHORTAGE-001"
BUCKETS = ["2026-12-01T18:00:00Z", "2026-12-02T18:00:00Z"]


@pytest.fixture(scope="module")
def identity_material():
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    verifier = PinnedOidcVerifier(ISSUER,AUDIENCE,{"synthetic-key":public})
    signer = crypt.RSASigner.from_string(private,key_id="synthetic-key")
    def token(subject="synthetic-manager", **updates):
        now = int(time.time())
        payload = {"iss":ISSUER,"aud":AUDIENCE,"sub":subject,"iat":now-1,"exp":now+300}
        payload.update(updates)
        return jwt.encode(signer,payload).decode("ascii")
    return verifier,token


@pytest.fixture
def tool_context(seeded_db,identity_material):
    verifier,sign = identity_material
    provision_principal(seeded_db,"enterprise-manager","manager")
    binding = bind_subject(seeded_db,ISSUER,"synthetic-manager",AUDIENCE,"enterprise-manager",[INCIDENT])
    token = sign()
    session = ToolSession(seeded_db,token,verifier)
    yield seeded_db,session,verifier,sign,binding
    session.close()


def business_state(db):
    tables = ("orders","order_revisions","inventory","inventory_snapshots","reservations",
              "consents","consent_metadata","consent_revocations","workflow_plans",
              "workflow_approvals","workflow_runs","workflow_supply_claims","workflow_outbox","audit_events")
    with db.connect() as conn:
        return {t:conn.execute(sql.SQL("SELECT * FROM {} ORDER BY 1").format(sql.Identifier(t))).fetchall()
                for t in tables}


@pytest.mark.postgres
def test_private_tool_capability_cannot_be_serialized_or_copied(tool_context):
    import copy
    import pickle
    _,session,_,_,_=tool_context
    for operation in (pickle.dumps,copy.copy,copy.deepcopy):
        with pytest.raises(TypeError,match="cannot be serialized"):
            operation(session)


def scoped_recovery(db):
    token = provision_principal(db,"local-planner","planner")
    now = datetime.now(timezone.utc)
    return propose_recovery(db,token,{"snapshot":{"incident_id":INCIDENT,
        "buckets":[(now+timedelta(hours=1)).isoformat(),(now+timedelta(hours=25)).isoformat()]}})


@pytest.mark.postgres
def test_five_real_tools_execute_without_business_or_audit_writes(tool_context):
    db,session,_,_,_ = tool_context
    stored = scoped_recovery(db)
    before = business_state(db)
    summary = session.call("incident_summary",{"incident_id":INCIDENT})
    snapshot = session.call("planning_snapshot",{"incident_id":INCIDENT,"buckets":BUCKETS})
    solved = session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS,
        "hypothetical":{"A":{"minimum":20},"B":{"minimum":10},"C":{"minimum":30}}})
    simulation = session.call("simulate_recovery",{"incident_id":INCIDENT,"plan_ref":solved["plan_ref"]})
    status = session.call("recovery_status",{"incident_id":INCIDENT,"plan_hash":stored["plan_hash"]})
    assert {r["id"] for r in summary["orders"]}=={"A","B","C"}
    assert sum(l["quantity"] for l in snapshot["scenario"]["supply"] if l["status"]=="ON_HAND")==60
    assert solved["plan"]["solver"]["status"]=="OPTIMAL" and solved["plan"]["validation"]["valid"]
    assert solved["plan"]["objectives"]["weighted_minimum_shortfall"]==0
    assert simulation["simulation"]["valid"] and not simulation["simulation"]["constraint_violations"]
    assert status["run"]["state"]=="AWAITING_APPROVAL"
    for output in (summary,snapshot,solved,simulation,status):
        assert not output["authorized_for_execution"]
        assert not output["enterprise_connected"] and not output["external_inference_performed"]
    assert business_state(db)==before


@pytest.mark.postgres
def test_snapshot_does_not_leak_outside_order_holds_or_unrelated_resources(tool_context):
    db,session,_,_,_ = tool_context
    with db.connect() as conn:
        conn.execute("INSERT INTO customers(id,name) VALUES ('PRIVATE-CUSTOMER','Synthetic private customer')")
        conn.execute("""INSERT INTO orders(id,customer_id,sku_id,warehouse_id,quantity,original_due_at,original_terms)
            VALUES ('PRIVATE-ORDER','PRIVATE-CUSTOMER','DEMO-BEARING-001','WH-DEMO',5,'2026-12-01T18:00:00Z','{}')""")
        conn.execute("INSERT INTO order_revisions(order_id,version,terms) VALUES ('PRIVATE-ORDER',1,'{}')")
        conn.execute("INSERT INTO skus(id,name) VALUES ('PRIVATE-SKU','Synthetic private SKU')")
        conn.execute("INSERT INTO warehouses(id,name) VALUES ('PRIVATE-WH','Synthetic private warehouse')")
        conn.execute("INSERT INTO inventory(sku_id,warehouse_id,on_hand,observed_at) VALUES ('PRIVATE-SKU','PRIVATE-WH',123,clock_timestamp())")
        conn.execute("""INSERT INTO supply_events(id,sku_id,warehouse_id,quantity,arrival_at,status,source,source_event_id)
            VALUES ('PRIVATE-SUPPLY','PRIVATE-SKU','PRIVATE-WH',99,'2026-12-02T08:00:00Z','CONFIRMED','private-source','private-event')""")
    reserve_stock(db,{"idempotency_key":"private-hold","items":[{"order_id":"PRIVATE-ORDER","quantity":5,
        "expected_order_version":1,"expected_inventory_version":1}]})
    output = session.call("planning_snapshot",{"incident_id":INCIDENT,"buckets":BUCKETS})
    body = json.dumps(output)
    assert all(secret not in body for secret in ("PRIVATE-ORDER","PRIVATE-CUSTOMER","PRIVATE-SKU","PRIVATE-WH","PRIVATE-SUPPLY"))
    assert sum(l["quantity"] for l in output["scenario"]["supply"] if l["status"]=="ON_HAND")==55


@pytest.mark.postgres
def test_actual_committed_future_claims_reduce_snapshot_availability(recovery,identity_material):
    from flexsetu.workflow import commit_recovery
    db,tokens,request,_,_,approval = prepared(recovery)
    committed = commit_recovery(db,tokens["manager"],{"approval_id":approval["approval_id"],
                                                     "idempotency_key":"enterprise-claims"})
    assert committed["future_units_claimed"]==40
    verifier,sign = identity_material
    bind_subject(db,ISSUER,"synthetic-manager",AUDIENCE,"manager",[INCIDENT])
    session = ToolSession(db,sign(),verifier)
    before = business_state(db)
    output = session.call("planning_snapshot",{"incident_id":INCIDENT,
        "buckets":[point.isoformat() for point in request["snapshot"]["buckets"]]})
    lots = output["scenario"]["supply"]
    assert sum(l["quantity"] for l in lots if l["status"]=="CONFIRMED")==0
    assert sum(l["quantity"] for l in lots if l["status"]=="ON_HAND")==60
    assert output["scenario"]["source_versions"]["claimed_supply:SUPPLY-001"]==40
    assert business_state(db)==before
    session.close()


@pytest.mark.postgres
@pytest.mark.parametrize("change", ["binding","principal"])
def test_identity_revocation_is_rechecked_on_every_call(tool_context,change):
    db,session,_,_,binding = tool_context
    assert session.call("incident_summary",{"incident_id":INCIDENT})
    if change=="binding":
        revoke_binding(db,binding)
    else:
        revoke_principal(db,"enterprise-manager")
    with pytest.raises(Conflict):
        session.call("incident_summary",{"incident_id":INCIDENT})


@pytest.mark.postgres
def test_revocation_during_calculation_drops_result(tool_context,monkeypatch):
    from flexsetu import enterprise_tools
    db,session,_,_,binding = tool_context
    original = enterprise_tools.solve
    def revoke_after_solving(scenario):
        result = original(scenario)
        revoke_binding(db,binding)
        return result
    monkeypatch.setattr(enterprise_tools,"solve",revoke_after_solving)
    with pytest.raises(Conflict):
        session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})


@pytest.mark.postgres
@pytest.mark.parametrize("corruption", ["allocation", "scope", "input_hash"])
def test_invalid_solver_output_fails_closed_against_original_scope(tool_context,monkeypatch,corruption):
    from flexsetu import enterprise_tools
    _,session,_,_,_ = tool_context
    original = enterprise_tools.solve
    def invalid(scenario):
        result = original(scenario)
        if corruption=="allocation":
            row = result.allocations[0].model_copy(update={"quantity":100000})
            return result.model_copy(update={"allocations":(row,)})
        if corruption=="scope":
            other = scenario.model_copy(update={"id":"PRIVATE-SOLVER-INCIDENT"})
            return result.model_copy(update={"scenario":other})
        return result.model_copy(update={"input_hash":"0"*64})
    monkeypatch.setattr(enterprise_tools,"solve",invalid)
    result = session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    assert result["outcome"]=="ESCALATED" and result["plan_ref"] is None
    assert result["plan"]["allocations"]==[] and result["plan"]["solver"]["status"]=="MODEL_INVALID"
    assert not result["plan"]["validation"]["valid"]
    assert "PRIVATE-SOLVER-INCIDENT" not in json.dumps(result)


@pytest.mark.postgres
def test_unmapped_incident_cannot_be_read_even_when_it_exists(tool_context):
    db,session,_,_,_ = tool_context
    with db.connect() as conn:
        conn.execute("INSERT INTO incidents(id,kind,detected_at) VALUES ('OTHER-INCIDENT','SHORTAGE',clock_timestamp())")
        conn.execute("INSERT INTO incident_orders VALUES ('OTHER-INCIDENT','A')")
    with pytest.raises(Conflict):
        session.call("incident_summary",{"incident_id":"OTHER-INCIDENT"})


@pytest.mark.postgres
def test_recovery_hash_does_not_bypass_incident_scope(tool_context):
    db,session,_,_,_ = tool_context
    planner = provision_principal(db,"private-planner","planner")
    with db.connect() as conn:
        conn.execute("INSERT INTO incidents(id,kind,detected_at) VALUES ('PRIVATE-INCIDENT','SHORTAGE',clock_timestamp())")
        conn.execute("INSERT INTO incident_orders VALUES ('PRIVATE-INCIDENT','A')")
    now = datetime.now(timezone.utc)
    private = propose_recovery(db,planner,{"snapshot":{"incident_id":"PRIVATE-INCIDENT",
        "buckets":[(now+timedelta(hours=1)).isoformat()]}})
    with pytest.raises(Conflict) as hidden:
        session.call("recovery_status",{"incident_id":INCIDENT,"plan_hash":private["plan_hash"]})
    with pytest.raises(Conflict) as missing:
        session.call("recovery_status",{"incident_id":INCIDENT,"plan_hash":"0"*64})
    assert str(hidden.value)==str(missing.value)


@pytest.mark.postgres
def test_plan_refs_are_session_and_incident_scoped(tool_context):
    db,session,verifier,sign,_ = tool_context
    solved = session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    other = ToolSession(db,sign(),verifier)
    with pytest.raises(Conflict):
        other.call("simulate_recovery",{"incident_id":INCIDENT,"plan_ref":solved["plan_ref"]})
    with db.connect() as conn:
        conn.execute("INSERT INTO incidents(id,kind,detected_at) VALUES ('SECOND-INCIDENT','SHORTAGE',clock_timestamp())")
        conn.execute("INSERT INTO incident_orders VALUES ('SECOND-INCIDENT','A')")
    bind_subject(db,ISSUER,"multi-scope",AUDIENCE,"enterprise-manager",[INCIDENT,"SECOND-INCIDENT"])
    multi = ToolSession(db,sign("multi-scope"),verifier)
    plan = multi.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    with pytest.raises(Conflict):
        multi.call("simulate_recovery",{"incident_id":"SECOND-INCIDENT","plan_ref":plan["plan_ref"]})
    other.close(); multi.close()


@pytest.mark.postgres
def test_returned_data_cannot_mutate_cached_plan(tool_context):
    _,session,_,_,_ = tool_context
    result = session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    result["plan"]["allocations"][0]["quantity"]=100000
    simulation = session.call("simulate_recovery",{"incident_id":INCIDENT,"plan_ref":result["plan_ref"]})
    assert simulation["simulation"]["valid"]


@pytest.mark.postgres
def test_call_and_cache_budgets_are_enforced(tool_context):
    db,_,verifier,sign,_ = tool_context
    limited = ToolSession(db,sign(),verifier,max_calls=1)
    limited.call("incident_summary",{"incident_id":INCIDENT})
    with pytest.raises(Conflict,match="budget"):
        limited.call("incident_summary",{"incident_id":INCIDENT})
    cached = ToolSession(db,sign(),verifier,max_cached_plans=1)
    cached.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    with pytest.raises(Conflict,match="cached plan limit"):
        cached.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    limited.close();cached.close()


@pytest.mark.postgres
def test_ttl_and_output_bounds_fail_closed(tool_context,monkeypatch):
    from flexsetu import enterprise_tools
    db,_,verifier,sign,_ = tool_context
    session = ToolSession(db,sign(),verifier,ttl_seconds=1)
    clock = enterprise_tools.monotonic
    monkeypatch.setattr(enterprise_tools,"monotonic",lambda:clock()+2)
    with pytest.raises(Conflict,match="expired"):
        session.call("incident_summary",{"incident_id":INCIDENT})
    monkeypatch.setattr(enterprise_tools,"monotonic",clock)
    tiny = ToolSession(db,sign(),verifier,max_output_bytes=1024)
    with pytest.raises(Conflict,match="output size"):
        tiny.call("planning_snapshot",{"incident_id":INCIDENT,"buckets":BUCKETS})
    session.close();tiny.close()


@pytest.mark.postgres
def test_close_invalidates_immediately_during_running_calculation(tool_context,monkeypatch):
    from flexsetu import enterprise_tools
    _,session,_,_,_ = tool_context
    started,release = Event(),Event()
    original = enterprise_tools.solve
    def held(scenario):
        started.set()
        assert release.wait(timeout=5)
        return original(scenario)
    monkeypatch.setattr(enterprise_tools,"solve",held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(session.call,"solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
        assert started.wait(timeout=5)
        session.close()
        assert session._closed and not session._plans and not session._token
        release.set()
        with pytest.raises(Conflict):
            future.result(timeout=10)
    assert not session._plans


@pytest.mark.postgres
def test_global_calculation_capacity_is_bounded(tool_context):
    from flexsetu import enterprise_tools
    _,session,_,_,_ = tool_context
    assert enterprise_tools._calculations.acquire(blocking=False)
    assert enterprise_tools._calculations.acquire(blocking=False)
    try:
        with pytest.raises(Conflict,match="capacity"):
            session.call("solve_recovery",{"incident_id":INCIDENT,"buckets":BUCKETS})
    finally:
        enterprise_tools._calculations.release();enterprise_tools._calculations.release()


@pytest.mark.parametrize("name",["commit_recovery","approve_recovery","confirm_consent","reserve_stock","sql",None,[]])
def test_mutation_tools_and_unknown_names_are_not_registered(name):
    session = ToolSession(object(),"not-a-credential",object())
    with pytest.raises(Conflict,match="not allowed"):
        session.call(name,{})
    assert ALLOWED_TOOLS=={"incident_summary","planning_snapshot","solve_recovery","simulate_recovery","recovery_status"}


@pytest.mark.parametrize("payload", [
    {"incident_id":INCIDENT,"role":"manager"},
    {"incident_id":INCIDENT,"token":"sensitive-token"},
    {"incident_id":INCIDENT,"user_id":"enterprise-manager"},
    {"incident_id":INCIDENT,"sql":"DROP TABLE inventory"},
    {"incident_id":"x"*17000},
    {"incident_id":float("nan")},
    {"incident_id":True},
    ["not-an-object"],
])
def test_hostile_payloads_are_rejected_before_database_access(payload):
    session = ToolSession(object(),"not-a-credential",object())
    with pytest.raises(Conflict,match="input rejected") as error:
        session.call("incident_summary",payload)
    assert "sensitive-token" not in str(error.value) and "DROP TABLE" not in str(error.value)


@pytest.mark.parametrize("config", [{"max_calls":True},{"max_calls":13},{"ttl_seconds":31},
                                    {"max_output_bytes":131073},{"max_cached_plans":4}])
def test_configuration_bounds_cannot_be_increased(config):
    with pytest.raises(ValueError):
        ToolSession(object(),"token",object(),**config)


@pytest.mark.postgres
def test_driver_exception_is_sanitized(tool_context,monkeypatch):
    db,session,_,_,_ = tool_context
    class Unavailable:
        def connect(self):
            raise psycopg.OperationalError("password=secret-token host=private-host")
    session._db = Unavailable()
    with pytest.raises(Conflict) as error:
        session.call("incident_summary",{"incident_id":INCIDENT})
    assert "secret-token" not in str(error.value) and "private-host" not in str(error.value)
