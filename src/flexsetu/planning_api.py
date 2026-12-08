"""Bounded local calculations; no business writes or execution capability."""
from contextlib import contextmanager
from importlib.resources import files
import json
from threading import BoundedSemaphore
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from flexsetu.benchmark import compare
from flexsetu.demo import demo_bundle
from flexsetu.errors import NotFound
from flexsetu.negotiation import Question, rank_questions
from flexsetu.optimizer import solve
from flexsetu.planning import Contract, RecoveryPlan, Scenario, checked_scenario
from flexsetu.schemas import Identifier
from flexsetu.simulation import SimulationConfig, simulate
from flexsetu.snapshot import SnapshotRequest, load_snapshot
from flexsetu.strategies import baseline

_slots=BoundedSemaphore(2)


@contextmanager
def computation():
    if not _slots.acquire(blocking=False):
        raise HTTPException(429,"Local calculation capacity is busy; retry later.")
    try:
        yield
    except NotFound as exc:
        raise HTTPException(404,str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422,"Invalid calculation input or planning limit exceeded.") from exc
    finally:
        _slots.release()


def bounded(scenario: Scenario, seconds: float=2) -> Scenario:
    scenario=checked_scenario(scenario)
    if (len(scenario.orders)>10 or len(scenario.supply)>20 or len(scenario.routes)>8
            or len(scenario.buckets)>8):
        raise ValueError("HTTP scenario size limit exceeded")
    data=scenario.model_dump()
    data["config"]["max_seconds"]=min(scenario.config.max_seconds,seconds)
    data["config"]["deterministic_time"]=min(scenario.config.deterministic_time,seconds/4)
    return checked_scenario(data)


class PlanRequest(Contract):
    scenario: Scenario
    strategy: Literal["optimizer","fcfs","priority"]="optimizer"


class RankRequest(Contract):
    scenario: Scenario
    questions: tuple[Question,...]=Field(max_length=5)
    contacted: tuple[Identifier,...]=Field(default=(),max_length=5)
    refused_customers: tuple[Identifier,...]=Field(default=(),max_length=5)


class SimulateRequest(Contract):
    plan: RecoveryPlan
    config: SimulationConfig=Field(default_factory=SimulationConfig)


class CompareRequest(Contract):
    budget: Annotated[int,Field(strict=True,ge=0,le=3)]=3
    seed: Annotated[int,Field(strict=True,ge=0,le=2147483647)]=0


class CalculationBodyLimit:
    """Bound JSON accumulation before validation, including chunked bodies."""
    def __init__(self,app,max_bytes=262144):
        self.app=app; self.max_bytes=max_bytes

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope.get("method")!="POST" or not scope.get("path","").startswith(("/v1/planning/","/v1/voice/")):
            return await self.app(scope,receive,send)
        max_bytes=4096 if scope.get("path","").startswith("/v1/voice/") else self.max_bytes
        chunks=[]; size=0
        while True:
            message=await receive()
            if message["type"]=="http.disconnect": return
            body=message.get("body",b""); size+=len(body)
            if size>max_bytes:
                from starlette.responses import JSONResponse
                return await JSONResponse({"detail":"Calculation body size limit exceeded."},status_code=413)(scope,receive,send)
            chunks.append(body)
            if not message.get("more_body",False): break
        payload=b"".join(chunks)
        try:
            from flexsetu.importing import _no_duplicate_keys
            def reject_constant(value):
                raise ValueError("nonstandard JSON number")
            json.loads(payload,object_pairs_hook=_no_duplicate_keys,parse_constant=reject_constant)
        except (ValueError,RecursionError,UnicodeError):
            from starlette.responses import JSONResponse
            return await JSONResponse({"detail":"Invalid calculation JSON."},status_code=422)(scope,receive,send)
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True
                return {"type":"http.request","body":payload,"more_body":False}
            return await receive()
        return await self.app(scope,replay,send)


def router(require_database) -> APIRouter:
    r=APIRouter(prefix="/v1/planning",tags=["Proposals only"])

    @r.get("/demo")
    def demo():
        return demo_bundle().scenario

    @r.post("/snapshot")
    def snapshot(request:SnapshotRequest,db=Depends(require_database)):
        with computation(): return load_snapshot(db,request)

    @r.post("/plans")
    def plans(request:PlanRequest):
        with computation():
            scenario=bounded(request.scenario)
            return solve(scenario) if request.strategy=="optimizer" else baseline(scenario,request.strategy)

    @r.post("/questions")
    def questions(request:RankRequest):
        with computation():
            return rank_questions(bounded(request.scenario,0.25),request.questions,
                contacted=request.contacted,refused_customers=request.refused_customers)

    @r.post("/simulations")
    def simulations(request:SimulateRequest):
        with computation():
            bounded(request.plan.scenario)
            return simulate(request.plan,request.config)

    @r.post("/compare")
    def comparison(request:CompareRequest):
        with computation():
            b=demo_bundle()
            return compare(bounded(b.scenario,0.25),b.truth,b.questions,b.responses,budget=request.budget,seed=request.seed)

    @r.get("/benchmarks")
    def benchmarks():
        resource=files("flexsetu").joinpath("data/benchmark-summary.json")
        if not resource.is_file():
            raise HTTPException(503,"No verified benchmark summary is packaged.")
        return json.loads(resource.read_text(encoding="utf-8"))

    return r
