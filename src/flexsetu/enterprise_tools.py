"""Scoped local read/calculation tools for Enterprise integration preparation.

These operations execute real PostgreSQL reads, CP-SAT and SimPy. They do not
connect to Enterprise, infer identity from model text, or mutate business data.
Raw identity credentials stay in the server-owned session, outside tool schemas.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import secrets
from threading import BoundedSemaphore, RLock
from time import monotonic
from typing import Annotated, Literal

from pydantic import Field, ValidationError
import psycopg

from flexsetu.database import Database
from flexsetu.enterprise_identity import PinnedOidcVerifier, resolve_identity
from flexsetu.errors import Conflict, NotFound
from flexsetu.optimizer import make_plan, solve
from flexsetu.planning import Contract, Preference, RecoveryPlan, Scenario, Validation
from flexsetu.schemas import Identifier, UtcTimestamp
from flexsetu.simulation import SimulationConfig, simulate
from flexsetu.snapshot import SnapshotRequest
from flexsetu.validation import validate_allocations
from flexsetu.workflow import _available_snapshot, _load_plan

ALLOWED_TOOLS = frozenset({"incident_summary", "planning_snapshot", "solve_recovery",
                           "simulate_recovery", "recovery_status"})
_calculations = BoundedSemaphore(2)
_HASH = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]


class IncidentRequest(Contract):
    incident_id: Identifier


class PlanningRequest(IncidentRequest):
    buckets: tuple[UtcTimestamp, ...] = Field(min_length=1, max_length=8)


class SolveRequest(PlanningRequest):
    hypothetical: dict[Identifier, Preference] = Field(default_factory=dict, max_length=10)
    fairness: Literal["none", "minimax_customer_shortfall"] = "none"


class SimulateRequest(IncidentRequest):
    plan_ref: Identifier
    config: SimulationConfig = Field(default_factory=SimulationConfig)


class StatusRequest(IncidentRequest):
    plan_hash: _HASH


REQUESTS = {"incident_summary": IncidentRequest, "planning_snapshot": PlanningRequest,
            "solve_recovery": SolveRequest, "simulate_recovery": SimulateRequest,
            "recovery_status": StatusRequest}


@contextmanager
def _calculation_slot():
    if not _calculations.acquire(blocking=False):
        raise Conflict("Local enterprise calculation capacity is busy.")
    try:
        yield
    finally:
        _calculations.release()


def _bounded_scenario(scenario):
    if (len(scenario.orders)>10 or len(scenario.supply)>20 or len(scenario.routes)>8
            or len(scenario.buckets)>8):
        raise Conflict("Enterprise calculation size limit exceeded.")
    data = scenario.model_dump()
    data["config"]["max_seconds"] = min(scenario.config.max_seconds, 1.0)
    data["config"]["deterministic_time"] = min(scenario.config.deterministic_time, 0.1)
    return Scenario.model_validate(data)


def _scoped_snapshot(conn, request):
    """Keep shared-resource availability, remove unrelated records/identities.

    The underlying projection reconciles all holds in the consistent transaction;
    other orders' stock remains unavailable, without disclosing their identities.
    """
    base = _available_snapshot(conn, SnapshotRequest(incident_id=request.incident_id,
                                                   buckets=request.buckets))
    resources = {(o.sku,o.warehouse) for o in base.orders}
    order_ids = {o.id for o in base.orders}
    lots = tuple(l for l in base.supply if (l.sku,l.warehouse) in resources)
    visible_supply = {base.source_versions["supply_lot:"+l.id] for l in lots
                      if "supply_lot:"+l.id in base.source_versions}
    sources = {}
    for name,value in base.source_versions.items():
        parts = name.split(":")
        if (name=="postgres_snapshot" or parts[0]=="order" and parts[1] in order_ids
                or parts[0]=="hold" and parts[1] in order_ids
                or parts[0]=="inventory" and tuple(parts[1:]) in resources
                or parts[0] in {"supply", "claimed_supply"} and parts[1] in visible_supply
                or parts[0]=="supply_lot" and value in visible_supply):
            sources[name] = value
    data = base.model_dump()
    data.update(supply=lots, source_versions=sources)
    # The identifier now hashes this scoped view, not unrelated raw input rows.
    data["snapshot_id"] = "scoped-enterprise-snapshot"
    scoped = Scenario.model_validate(data)
    data["snapshot_id"] = sha256(json.dumps(scoped.model_dump(mode="json"),sort_keys=True,
                                           separators=(",", ":")).encode()).hexdigest()
    return _bounded_scenario(Scenario.model_validate(data))


@dataclass(frozen=True)
class _CachedPlan:
    incident_id: str
    plan: RecoveryPlan


class ToolSession:
    """Finite server-owned capability, with no credential-bearing model state.

    This class is a local adapter preparation, not an exposed authenticated HTTP
    service. A caller cannot provide a Scenario, principal, SQL query or approval.
    """
    def __init__(self, db: Database, token: str, verifier: PinnedOidcVerifier, *,
                 max_calls: int = 12, ttl_seconds: int = 30,
                 max_output_bytes: int = 131072, max_cached_plans: int = 3):
        for value,low,high in ((max_calls,1,12),(ttl_seconds,1,30),
                               (max_output_bytes,1024,131072),(max_cached_plans,1,3)):
            if type(value) is not int or not low<=value<=high:
                raise ValueError("Invalid bounded enterprise tool configuration.")
        self._db = db
        self._token = token
        self._verifier = verifier
        self._deadline = monotonic()+ttl_seconds
        self._max_calls = max_calls
        self._max_output_bytes = max_output_bytes
        self._max_cached_plans = max_cached_plans
        self._calls = 0
        self._plans: dict[str,_CachedPlan] = {}
        self._lock = RLock()
        self._cache_lock = RLock()
        self._closed = False

    def __reduce_ex__(self, protocol):
        # A request capability captures a private identity credential and local
        # DB access. It must not become a cloudpickle/AdkApp deployment artifact.
        raise TypeError("Local identity-bound tool sessions cannot be serialized.")

    def close(self):
        # Cancellation must invalidate immediately, without waiting for a
        # calculation holding the call-serialization lock to return.
        self._closed = True
        self._token = ""
        with self._cache_lock:
            self._plans.clear()

    def _time(self):
        if self._closed or monotonic()>=self._deadline:
            raise Conflict("Enterprise tool session is closed or expired.")

    @contextmanager
    def _read(self, incident_id):
        with self._db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            identity = resolve_identity(conn, self._token, self._verifier, incident_id)
            yield conn, identity

    def _recheck(self, incident_id):
        self._time()
        with self._read(incident_id):
            pass

    def call(self, name: str, payload: dict) -> dict:
        with self._lock:
            self._time()
            if self._calls>=self._max_calls:
                raise Conflict("Enterprise tool call budget exhausted.")
            self._calls += 1
            if not isinstance(name,str) or name not in ALLOWED_TOOLS:
                raise Conflict("Enterprise tool is not allowed.")
            try:
                if not isinstance(payload,dict):
                    raise ValueError("object required")
                body = json.dumps(payload,allow_nan=False,separators=(",", ":"))
                if len(body.encode())>16384:
                    raise ValueError("body limit")
                request = REQUESTS[name].model_validate(json.loads(body))
            except (ValidationError,ValueError,TypeError,RecursionError,UnicodeError):
                raise Conflict("Enterprise tool input rejected.") from None
            try:
                if name=="incident_summary":
                    result = self._incident(request)
                elif name=="planning_snapshot":
                    with self._read(request.incident_id) as (conn,_):
                        scenario = _scoped_snapshot(conn,request)
                    result = {"scenario":scenario.model_dump(mode="json")}
                elif name=="solve_recovery":
                    result = self._solve(request)
                elif name=="simulate_recovery":
                    result = self._simulate(request)
                else:
                    result = self._status(request)
                # A solver/simulator can outlast an authorization or revocation.
                # Do not return its data under the original stale read alone.
                self._recheck(request.incident_id)
                result.update(authorized_for_execution=False,enterprise_connected=False,
                              external_inference_performed=False,
                              scope="Authorized incident orders and matching resource lots only.")
                output = json.dumps(result,allow_nan=False,separators=(",", ":"))
                if len(output.encode())>self._max_output_bytes:
                    raise Conflict("Enterprise tool output size limit exceeded.")
                self._time()
                return json.loads(output)
            except psycopg.Error:
                raise Conflict("Enterprise local database operation unavailable.") from None
            except (NotFound,ValidationError,ValueError,TypeError,RecursionError,UnicodeError) as exc:
                if isinstance(exc,Conflict):
                    raise
                raise Conflict("Enterprise tool calculation or reference rejected.") from None

    def _incident(self, request):
        with self._read(request.incident_id) as (conn,_):
            incident = conn.execute("SELECT id,kind,status,detected_at FROM incidents WHERE id=%s",
                                    (request.incident_id,)).fetchone()
            rows = conn.execute("""SELECT o.id,o.customer_id,o.sku_id,o.warehouse_id,o.quantity,
                o.original_due_at,o.version FROM orders o JOIN incident_orders io ON io.order_id=o.id
                WHERE io.incident_id=%s ORDER BY o.id LIMIT 11""", (request.incident_id,)).fetchall()
            if incident is None or not rows or len(rows)>10:
                raise Conflict("Enterprise incident is unavailable or exceeds limits.")
            holds = conn.execute("""SELECT r.order_id,SUM(r.quantity)::bigint AS quantity
                FROM reservations r JOIN incident_orders io ON io.order_id=r.order_id
                WHERE io.incident_id=%s GROUP BY r.order_id ORDER BY r.order_id""",
                (request.incident_id,)).fetchall()
        return {"incident":{**incident,"detected_at":incident["detected_at"].isoformat()},
                "orders":[{**r,"original_due_at":r["original_due_at"].isoformat()} for r in rows],
                "on_hand_holds":holds,"holds_are_delivered_units":False}

    def _solve(self, request):
        with self._cache_lock:
            if len(self._plans)>=self._max_cached_plans:
                raise Conflict("Enterprise cached plan limit exceeded.")
        with self._read(request.incident_id) as (conn,_):
            scenario = _scoped_snapshot(conn,request)
        data = scenario.model_dump()
        data["hypothetical"] = request.hypothetical
        data["config"]["fairness"] = request.fairness
        scenario = Scenario.model_validate(data)
        with _calculation_slot():
            candidate = solve(scenario)
        # Recompute against the requested scoped input, not a solver-returned
        # substitute Scenario. Even corrupted solver output must fail closed.
        valid = validate_allocations(scenario,candidate.allocations)
        consistent = (candidate.input_hash==scenario.fingerprint
                      and candidate.scenario.fingerprint==scenario.fingerprint
                      and candidate.validation.valid and valid.valid)
        if candidate.solver.status not in {"OPTIMAL","FEASIBLE"} or not consistent:
            outcome = candidate.solver
            if outcome.status in {"OPTIMAL","FEASIBLE"}:
                outcome = outcome.model_copy(update={"status":"MODEL_INVALID"})
            invalid = Validation(valid=False,violations=("No validated scoped solver solution.",))
            rejected = make_plan(scenario,(),outcome,"enterprise-tool",invalid=invalid)
            return {"plan_ref":None,"plan":rejected.model_dump(mode="json"),"outcome":"ESCALATED"}
        plan = make_plan(scenario,candidate.allocations,candidate.solver,candidate.strategy,
                         reasons=candidate.reasons)
        ref = "plan-"+secrets.token_urlsafe(18)
        with self._cache_lock:
            self._time()
            self._plans[ref] = _CachedPlan(request.incident_id,plan)
        return {"plan_ref":ref,"plan":plan.model_dump(mode="json"),"outcome":"PROPOSAL"}

    def _simulate(self, request):
        with self._read(request.incident_id):
            pass
        with self._cache_lock:
            cached = self._plans.get(request.plan_ref)
        if cached is None or cached.incident_id!=request.incident_id:
            raise Conflict("Enterprise cached plan is unavailable in this session scope.")
        with _calculation_slot():
            simulation = simulate(cached.plan,request.config)
        return {"plan_ref":request.plan_ref,"simulation":simulation.model_dump(mode="json")}

    def _status(self, request):
        with self._read(request.incident_id) as (conn,_):
            exists = conn.execute("""SELECT plan_hash FROM workflow_plans WHERE plan_hash=%s
                AND payload->'scenario'->>'id'=%s""", (request.plan_hash,request.incident_id)).fetchone()
            if exists is None:
                raise Conflict("Recovery plan is unavailable in the authorized incident.")
            _,plan = _load_plan(conn,request.plan_hash)
            allowed = {r["order_id"] for r in conn.execute(
                "SELECT order_id FROM incident_orders WHERE incident_id=%s LIMIT 11",
                (request.incident_id,)).fetchall()}
            if (not allowed or len(allowed)>10 or plan.scenario.id!=request.incident_id
                    or not {o.id for o in plan.scenario.orders}<=allowed):
                raise Conflict("Recovery plan is unavailable in the authorized incident.")
            run = conn.execute("SELECT state,version FROM workflow_runs WHERE plan_hash=%s",
                               (request.plan_hash,)).fetchone()
            if run is None:
                raise Conflict("Recovery plan is unavailable in the authorized incident.")
        return {"plan_hash":request.plan_hash,"run":run,"unfulfilled":plan.unfulfilled,
                "solver_status":plan.solver.status,"objectives":plan.objectives,
                "validation":plan.validation.model_dump(mode="json")}
