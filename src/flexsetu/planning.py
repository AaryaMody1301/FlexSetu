"""Bounded proposal contracts. No type in this module grants execution authority."""
from hashlib import sha256
import json
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from flexsetu.schemas import Identifier, UtcTimestamp, _synthetic_only

Units = Annotated[int, Field(strict=True, ge=0, le=100_000)]
Bucket = Annotated[int, Field(strict=True, ge=0, le=23)]
Cost = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
Weight = Annotated[int, Field(strict=True, ge=1, le=1000)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


class Preference(Contract):
    minimum: Units
    min_bucket: Bucket = 0
    max_delay: Bucket = 23
    split_allowed: bool = Field(default=True, strict=True)
    alternative_warehouses: tuple[Identifier, ...] = Field(default=(), max_length=8)
    substitute_skus: tuple[Identifier, ...] = Field(default=(), max_length=8)


class PlanningOrder(Contract):
    id: Identifier
    customer_id: Identifier
    sku: Identifier
    warehouse: Identifier
    quantity: Units
    delivered: Units = 0
    original_due_at: UtcTimestamp
    created_at: UtcTimestamp
    priority: Weight = 1
    mandatory_original_units: Units = 0
    recorded: Preference | None = None
    # Public catalogue of supported questions; these are options, not preferences.
    candidate_warehouses: tuple[Identifier, ...] = Field(default=(), max_length=8)
    candidate_substitutes: tuple[Identifier, ...] = Field(default=(), max_length=8)

    @model_validator(mode="after")
    def quantities(self) -> Self:
        if self.delivered > self.quantity or self.mandatory_original_units > self.quantity-self.delivered:
            raise ValueError("invalid remaining or mandatory demand")
        if self.recorded and self.recorded.minimum > self.quantity-self.delivered:
            raise ValueError("minimum exceeds remaining demand")
        return self

    @property
    def remaining(self) -> int:
        return self.quantity-self.delivered


class SupplyLot(Contract):
    id: Identifier
    sku: Identifier
    warehouse: Identifier
    quantity: Units
    available_bucket: Bucket
    status: Literal["ON_HAND", "CONFIRMED", "UNCERTAIN", "CANCELLED", "RECEIVED"]
    reserved_for: Identifier | None = None
    version: Annotated[int, Field(strict=True, ge=1, le=2147483647)] = 1


class Route(Contract):
    id: Identifier
    origin: Identifier
    destination: Identifier
    lead_buckets: Bucket = 0
    capacity: tuple[Units, ...] = Field(min_length=1, max_length=24)
    unit_cost: Cost = 0
    shipment_cost: Cost = 0


class ModelConfig(Contract):
    max_seconds: Annotated[float, Field(strict=True, gt=0, le=5, allow_inf_nan=False)] = 2.0
    deterministic_time: Annotated[float, Field(strict=True, gt=0, le=2, allow_inf_nan=False)] = 0.2
    seed: Annotated[int, Field(strict=True, ge=0, le=2147483647)] = 0
    model_version: Literal["lexicographic-v1"] = "lexicographic-v1"
    # Omit the disabled extension so existing scenario hashes and Phase 2
    # serialized inputs keep their exact default identity.
    fairness: Literal["none", "minimax_customer_shortfall"] = Field(
        default="none", exclude_if=lambda value: value == "none")


class Scenario(Contract):
    id: Identifier
    synthetic: Annotated[Literal[True], BeforeValidator(_synthetic_only)] = True
    snapshot_id: str = Field(min_length=1, max_length=200)
    source_versions: dict[str, str | int] = Field(default_factory=dict, max_length=500)
    buckets: tuple[UtcTimestamp, ...] = Field(min_length=1, max_length=24)
    orders: tuple[PlanningOrder, ...] = Field(min_length=1, max_length=30)
    supply: tuple[SupplyLot, ...] = Field(default=(), max_length=80)
    routes: tuple[Route, ...] = Field(default=(), max_length=30)
    hypothetical: dict[Identifier, Preference] = Field(default_factory=dict, max_length=30)
    assumptions: tuple[str, ...] = Field(default=(), max_length=30)
    config: ModelConfig = Field(default_factory=ModelConfig)

    @model_validator(mode="after")
    def integrity(self) -> Self:
        if any(a >= b for a,b in zip(self.buckets,self.buckets[1:])):
            raise ValueError("buckets must increase strictly")
        if (self.buckets[-1]-self.buckets[0]).total_seconds() > 31*86400:
            raise ValueError("horizon exceeds 31 days")
        for records in (self.orders,self.supply,self.routes):
            if len({x.id for x in records}) != len(records):
                raise ValueError("duplicate record identifier")
        orders = {x.id:x for x in self.orders}
        if set(self.hypothetical)-orders.keys():
            raise ValueError("unknown hypothetical order")
        for lot in self.supply:
            if lot.available_bucket >= len(self.buckets):
                raise ValueError("supply outside horizon")
            if lot.reserved_for is not None:
                if lot.reserved_for not in orders:
                    raise ValueError("unknown reservation owner")
                o=orders[lot.reserved_for]
                if (lot.sku,lot.warehouse)!=(o.sku,o.warehouse) or lot.status!="ON_HAND":
                    raise ValueError("invalid reserved supply")
        for order in self.orders:
            if sum(l.quantity for l in self.supply if l.reserved_for==order.id)>order.remaining:
                raise ValueError("reserved supply exceeds remaining demand")
            for p in (self.hypothetical.get(order.id),order.recorded):
                if p and (p.minimum>order.remaining or p.min_bucket>=len(self.buckets)):
                    raise ValueError("preference outside remaining demand or horizon")
                if p and (set(p.alternative_warehouses)-set(order.candidate_warehouses) or
                          set(p.substitute_skus)-set(order.candidate_substitutes)):
                    raise ValueError("preference outside supported catalogue")
        if any(len(r.capacity)!=len(self.buckets) for r in self.routes):
            raise ValueError("route capacity must cover each departure bucket")
        if len(self.orders)*len(self.supply)*len(self.routes)*len(self.buckets)>100_000:
            raise ValueError("scenario computation limit exceeded")
        # A conservative expression bound, well below signed int64 and exact float integers.
        bound=sum(o.remaining for o in self.orders)*max(1,len(self.routes))*len(self.buckets)*2_000_000
        if bound>10**15:
            raise ValueError("numerical objective bound exceeded")
        return self

    def preference(self, order: PlanningOrder) -> Preference:
        due=next((i for i,t in enumerate(self.buckets) if t>=order.original_due_at),len(self.buckets)-1)
        return self.hypothetical.get(order.id) or order.recorded or Preference(minimum=order.remaining,min_bucket=due)

    @property
    def fingerprint(self) -> str:
        return sha256(json.dumps(self.model_dump(mode="json"),sort_keys=True,separators=(",",":")).encode()).hexdigest()


class Allocation(Contract):
    order_id: Identifier
    supply_id: Identifier
    route_id: Identifier
    dispatch_bucket: Bucket
    arrival_bucket: Bucket
    quantity: Annotated[int, Field(strict=True, gt=0, le=100_000)]


class Validation(Contract):
    valid: bool
    violations: tuple[str, ...] = ()


class SolverStage(Contract):
    name: str
    status: Literal["OPTIMAL","FEASIBLE","INFEASIBLE","UNKNOWN","MODEL_INVALID"]
    value: Annotated[int,Field(strict=True,ge=0,le=10**15)] | None = None
    best_bound: Annotated[float,Field(allow_inf_nan=False,ge=-(10**15),le=10**15)] | None = None


class SolverOutcome(Contract):
    status: Literal["OPTIMAL","FEASIBLE","INFEASIBLE","UNKNOWN","MODEL_INVALID"]
    version: str
    elapsed_seconds: Annotated[float,Field(ge=0,le=1_000_000,allow_inf_nan=False)]
    stages: tuple[SolverStage, ...] = Field(default=(),max_length=8)


class RecoveryPlan(Contract):
    scenario: Scenario
    input_hash: str
    strategy: str
    allocations: tuple[Allocation, ...] = Field(default=(),max_length=10000)
    unfulfilled: dict[str,Units] = Field(max_length=30)
    solver: SolverOutcome
    validation: Validation
    objectives: dict[str,int] = Field(default_factory=dict,max_length=8)
    assumptions: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    authorized_for_execution: Literal[False] = False


def checked_scenario(scenario: Scenario | dict) -> Scenario:
    """Deep revalidation also catches mutated nested dictionaries."""
    return Scenario.model_validate(scenario.model_dump() if isinstance(scenario,Scenario) else scenario)
