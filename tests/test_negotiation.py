"""Synthetic elicitation never turns hidden answers or preferences into consent."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from flexsetu.negotiation import (
    Question, QuestionOutcome, apply_response, elicit, rank_questions,
)
from flexsetu.planning import Scenario


def scenario(stock=60):
    now = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)
    return Scenario.model_validate({
        "id": "negotiation-test", "snapshot_id": "synthetic-v1",
        "buckets": [now, now+timedelta(days=1)],
        "orders": [dict(id=k, customer_id="CUSTOMER-"+k, sku="SKU", warehouse="WH",
                        quantity=q, original_due_at=now, created_at=now)
                   for k,q in (("A",40),("B",30),("C",30))],
        "supply": [dict(id="STOCK",sku="SKU",warehouse="WH",quantity=stock,
                        available_bucket=0,status="ON_HAND"),
                   dict(id="SUPPLY",sku="SKU",warehouse="WH",quantity=40,
                        available_bucket=1,status="CONFIRMED")],
        "routes": [dict(id="LOCAL",origin="WH",destination="WH",capacity=[100,100])],
    })


def question(order="A", value=20, *, cost=0, refusal=False, kind="minimum", suffix=""):
    outcomes = [QuestionOutcome(weight=1, value=value)]
    if refusal:
        outcomes.append(QuestionOutcome(weight=1, value=None))
    return Question(id="Q-"+order+"-"+kind+suffix, order_id=order, kind=kind,
                    outcomes=tuple(outcomes),contact_cost=cost)


@pytest.mark.parametrize("changes", [
    {"outcomes": [{"weight":0,"value":20}]},
    {"outcomes": [{"weight":True,"value":20}]},
    {"outcomes": [{"weight":1,"value":True}]},
    {"outcomes": [{"weight":1,"value":20},{"weight":2,"value":20}]},
    {"contact_cost": -1},
    {"kind": "consent"},
])
def test_invalid_question_contracts(changes):
    data = question().model_dump()
    data.update(changes)
    with pytest.raises(ValidationError):
        Question.model_validate(data)


def test_apply_response_preserves_original_and_recorded_information():
    s = scenario()
    before = deepcopy(s.model_dump())
    revised = apply_response(s, question(), 20)
    assert s.model_dump() == before
    assert revised.orders == s.orders
    assert revised.orders[0].recorded is None
    assert revised.hypothetical["A"].minimum == 20
    assert revised.hypothetical["A"].split_allowed == s.preference(s.orders[0]).split_allowed
    assert apply_response(s, question(refusal=True), None) == s


def test_unsupported_or_undeclared_response_fails_closed():
    s = scenario()
    with pytest.raises(ValueError, match="outside declared"):
        apply_response(s,question(),19)
    with pytest.raises(ValueError, match="outside declared"):
        apply_response(s,question(),None)
    with pytest.raises(ValueError, match="bounded relaxation"):
        rank_questions(s,[question(value=41)])
    with pytest.raises(ValueError, match="unsupported alternative"):
        rank_questions(s,[question(value="WH-OTHER",kind="warehouse")])
    with pytest.raises(ValueError, match="unsupported substitute"):
        rank_questions(s,[question(value="SKU-OTHER",kind="substitute")])


def test_all_supported_question_types_change_only_their_field():
    data = scenario().model_dump()
    data["orders"][0]["recorded"] = {"minimum":40,"max_delay":0,"split_allowed":False}
    data["orders"][0]["candidate_warehouses"] = ["WH-OTHER"]
    data["orders"][0]["candidate_substitutes"] = ["SKU-OTHER"]
    data["supply"] += (dict(id="OTHER",sku="SKU-OTHER",warehouse="WH-OTHER",quantity=20,
                           available_bucket=0,status="ON_HAND"),)
    data["routes"] += (dict(id="TRANSFER",origin="WH-OTHER",destination="WH",capacity=[10,10]),)
    s = Scenario.model_validate(data)
    cases = [("split",True,"split_allowed",True), ("delay",1,"max_delay",1),
             ("warehouse","WH-OTHER","alternative_warehouses",("WH-OTHER",)),
             ("substitute","SKU-OTHER","substitute_skus",("SKU-OTHER",))]
    for kind,value,field,expected in cases:
        updated = apply_response(s,question(value=value,kind=kind),value)
        p = updated.preference(updated.orders[0])
        assert getattr(p,field) == expected
        assert {k:v for k,v in p.model_dump().items() if k != field} == {
            k:v for k,v in s.preference(s.orders[0]).model_dump().items() if k != field}
        assert updated.orders == s.orders


def test_expected_net_benefit_and_deterministic_ties():
    s = scenario()
    a,b = question(cost=1),question("B",10,cost=1)
    ranked = rank_questions(s,[b,a])
    assert [r.question.id for r in ranked] == [a.id,b.id]
    assert all(r.current_weighted_unmet == 40 for r in ranked)
    assert all(r.expected_reduction == 20 and r.expected_net_benefit == 19 for r in ranked)
    assert all(r.net_numerator == 19 and r.net_denominator == 1 for r in ranked)
    assert ranked == rank_questions(s,[a,b])


def test_weights_are_explicit_assumptions_and_refusal_has_zero_benefit():
    a,b = question(refusal=True),question("B",10)
    ranked = rank_questions(scenario(),[a,b])
    assert ranked[0].question.id == b.id
    assert ranked[1].expected_reduction == 10
    assert "synthetic" in ranked[1].reason


def test_duplicate_ids_and_semantic_questions_are_rejected():
    q=question()
    with pytest.raises(ValueError, match="duplicate question identifier"):
        rank_questions(scenario(),[q,q])
    with pytest.raises(ValueError, match="duplicate customer question"):
        rank_questions(scenario(),[q,question(suffix="-other")])


def test_contacted_question_is_not_reconsidered_after_new_information():
    s = scenario()
    q = Question(id="Q",order_id="A",kind="minimum",outcomes=(
        QuestionOutcome(weight=1,value=40), QuestionOutcome(weight=1,value=20)))
    updated = apply_response(s,q,20)
    assert rank_questions(updated,[q],contacted=(q.id,)) == ()


def test_budget_and_no_useful_opportunity():
    q=question()
    result=elicit(scenario(),[q],{q.id:20},budget=0)
    assert not result.contacts and result.stop_reason == "budget_exhausted"
    result=elicit(scenario(100),[q],{q.id:20},budget=3)
    assert not result.contacts and result.stop_reason == "no_useful_question"
    assert result.authorized_for_execution is False
    assert result.plan.authorized_for_execution is False
    for bad in (True,-1,6,1.0):
        with pytest.raises(ValueError,match="contact budget"):
            elicit(scenario(),[q],{q.id:20},budget=bad)


def test_recalculation_stops_after_requirement_is_recovered():
    a,b=question(value=0),question("B",10)
    result=elicit(scenario(),[a,b],{a.id:0,b.id:10},budget=3)
    assert [c.question_id for c in result.contacts] == [a.id]
    assert result.stop_reason == "no_useful_question"
    assert result.plan.objectives["weighted_minimum_shortfall"] == 0
    assert result.plan.scenario.hypothetical.keys() == {"A"}
    assert not result.escalation


def test_refusal_blocks_more_contacts_to_same_customer():
    a,b=question(value=0,refusal=True),question("B",10)
    data=scenario().model_dump()
    data["orders"][0]["recorded"]={"minimum":40,"split_allowed":False}
    split=question(value=True,kind="split")
    result=elicit(Scenario.model_validate(data),[a,split,b],
                  {a.id:None,split.id:True,b.id:10},budget=5,policy="priority")
    assert result.contacts[0].refused
    assert split.id not in [c.question_id for c in result.contacts]
    assert "A" not in result.plan.scenario.hypothetical
    assert result.escalation


def test_customer_cap_random_seed_and_same_contact_budget():
    data=scenario().model_dump()
    data["orders"][1]["customer_id"]="CUSTOMER-A"
    s=Scenario.model_validate(data)
    a,b,c=question(),question("B",10),question("C",20)
    responses={a.id:20,b.id:10,c.id:20}
    first=elicit(s,[a,b,c],responses,budget=5,max_per_customer=1,policy="random",seed=17)
    second=elicit(s,[a,b,c],responses,budget=5,max_per_customer=1,policy="random",seed=17)
    assert first.contacts == second.contacts
    assert len(first.contacts) == 2
    assert len({c.customer_id for c in first.contacts}) == 2
    for policy in ("intelligent","priority","random"):
        result=elicit(s,[a,b,c],responses,budget=1,policy=policy,seed=17)
        assert len(result.contacts) == 1


def test_unasked_hidden_answers_do_not_leak_into_plans():
    s=scenario()
    a,b=question(value=0),question("B",10,refusal=True)
    first=elicit(s,[a,b],{a.id:0,b.id:10},budget=1)
    second=elicit(s,[a,b],{a.id:0,b.id:None},budget=1)
    assert first.contacts == second.contacts
    assert first.plan.allocations == second.plan.allocations
    assert first.plan.input_hash == second.plan.input_hash
    assert not s.hypothetical


def test_unknown_solver_outcome_is_never_scored_as_success(monkeypatch):
    from flexsetu import optimizer
    real=optimizer.solve(scenario())
    unknown=real.model_copy(update={"solver":real.solver.model_copy(update={"status":"UNKNOWN"})})
    monkeypatch.setattr(optimizer,"solve",lambda _:unknown)
    ranking=rank_questions(scenario(),[question()])
    assert not ranking[0].rankable
    assert ranking[0].expected_net_benefit is None
    q=question()
    result=elicit(scenario(),[q],{q.id:20},budget=1)
    assert not result.contacts and result.escalation
    assert result.stop_reason == "solver_unresolved"


def test_requires_explicit_selected_response():
    with pytest.raises(ValueError,match="no explicit synthetic response"):
        elicit(scenario(),[question()],{},budget=1)
