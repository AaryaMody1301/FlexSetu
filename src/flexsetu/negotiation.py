"""Deterministic, synthetic value-of-information questions; never customer consent.

Integer outcome weights describe explicit modelling assumptions, not calibrated
probabilities. Contact cost uses weighted-unmet utility units. Hidden answers are
accepted only by the isolated elicitation experiment, never by question ranking.
"""
from collections import Counter
from fractions import Fraction
import random
from typing import Annotated, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from flexsetu.planning import (
    Contract, Preference, RecoveryPlan, Scenario, checked_scenario,
)
from flexsetu.schemas import Identifier

QuestionKind = Literal["minimum", "split", "delay", "warehouse", "substitute"]
QuestionValue = (
    Annotated[int, Field(strict=True, ge=0, le=100_000)]
    | Annotated[bool, Field(strict=True)]
    | Identifier
    | None
)
_VALUE = TypeAdapter(QuestionValue)


class QuestionOutcome(Contract):
    weight: Annotated[int, Field(strict=True, ge=1, le=10_000)]
    value: QuestionValue


class Question(Contract):
    id: Identifier
    order_id: Identifier
    kind: QuestionKind
    outcomes: tuple[QuestionOutcome, ...] = Field(min_length=1, max_length=3)
    contact_cost: Annotated[int, Field(strict=True, ge=0, le=1000)] = 0

    @model_validator(mode="after")
    def outcome_types(self) -> Self:
        seen = set()
        for outcome in self.outcomes:
            value = outcome.value
            key = (type(value).__name__, value)
            if key in seen:
                raise ValueError("duplicate question outcome")
            seen.add(key)
            if value is None:
                continue
            expected = {"minimum": int, "split": bool, "delay": int,
                        "warehouse": str, "substitute": str}[self.kind]
            if type(value) is not expected:
                raise ValueError("outcome type does not match question kind")
            if self.kind == "delay" and value > 23:
                raise ValueError("delay exceeds bucket limit")
        return self


class QuestionRanking(Contract):
    question: Question
    current_weighted_unmet: int | None
    expected_reduction: float | None
    expected_net_benefit: float | None
    net_numerator: int | None
    net_denominator: int | None
    rankable: bool
    reason: str


class Contact(Contract):
    question_id: Identifier
    order_id: Identifier
    customer_id: Identifier
    kind: QuestionKind
    simulated_response: QuestionValue
    refused: bool
    contact_cost: int


class ElicitationResult(Contract):
    plan: RecoveryPlan
    contacts: tuple[Contact, ...]
    stop_reason: str
    escalation: bool
    contact_cost: int
    authorized_for_execution: Literal[False] = False


def _questions(scenario: Scenario, questions, *, inactive=(), refused_customers=()) -> tuple[Question, ...]:
    if not isinstance(questions, (tuple, list)) or len(questions) > 10:
        raise ValueError("at most ten bounded questions are supported")
    values = tuple(Question.model_validate(q.model_dump() if isinstance(q, Question) else q)
                   for q in questions)
    if len({q.id for q in values}) != len(values):
        raise ValueError("duplicate question identifier")
    if len({(q.order_id, q.kind) for q in values}) != len(values):
        raise ValueError("duplicate customer question")
    orders = {o.id: o for o in scenario.orders}
    for question in values:
        if question.order_id not in orders:
            raise ValueError("question refers to unknown order")
        order = orders[question.order_id]
        # Asked or refused questions remain syntactically validated, but old
        # outcomes must not be tested against subsequently discovered minima.
        if question.id in inactive or order.customer_id in refused_customers:
            continue
        preference = scenario.preference(order)
        for outcome in question.outcomes:
            value = outcome.value
            if value is None:
                continue
            if question.kind == "minimum" and value > min(order.remaining, preference.minimum):
                raise ValueError("minimum question must be a bounded relaxation")
            if question.kind == "delay" and value < preference.max_delay:
                raise ValueError("delay question must be a bounded relaxation")
            if question.kind == "warehouse":
                if value not in order.candidate_warehouses:
                    raise ValueError("unsupported alternative warehouse question")
                if not any(s.warehouse == value for s in scenario.supply) or not any(
                    r.origin == value and r.destination == order.warehouse for r in scenario.routes
                ):
                    raise ValueError("alternative warehouse has no supply and route")
            if question.kind == "substitute":
                if value not in order.candidate_substitutes or not any(
                    s.sku == value for s in scenario.supply
                ):
                    raise ValueError("unsupported substitute question")
    return values


def apply_response(scenario: Scenario, question: Question, value: QuestionValue) -> Scenario:
    """Return a new hypothetical scenario. Refusal preserves every planning input."""
    scenario = checked_scenario(scenario)
    question = _questions(scenario, (question,))[0]
    value = _VALUE.validate_python(value)
    if not any(type(value) is type(o.value) and value == o.value for o in question.outcomes):
        raise ValueError("response is outside declared synthetic outcomes")
    if value is None:
        return scenario
    order = next(o for o in scenario.orders if o.id == question.order_id)
    preference = scenario.preference(order)
    update = preference.model_dump()
    if question.kind == "minimum":
        update["minimum"] = value
    elif question.kind == "split":
        update["split_allowed"] = value
    elif question.kind == "delay":
        update["max_delay"] = value
    elif question.kind == "warehouse":
        update["alternative_warehouses"] = tuple(sorted(set(preference.alternative_warehouses) | {value}))
    else:
        update["substitute_skus"] = tuple(sorted(set(preference.substitute_skus) | {value}))
    data = scenario.model_dump()
    data["hypothetical"][order.id] = Preference.model_validate(update)
    return checked_scenario(data)


def _proven_loss(plan: RecoveryPlan) -> int | None:
    if plan.solver.status not in ("OPTIMAL", "FEASIBLE") or not plan.validation.valid:
        return None
    # Later objective timeouts are harmless to the already-proven primary optimum.
    if (not plan.solver.stages
            or plan.solver.stages[0].name != "weighted_minimum_shortfall"
            or plan.solver.stages[0].status != "OPTIMAL"):
        return None
    return plan.objectives.get("weighted_minimum_shortfall")


def rank_questions(scenario: Scenario, questions, contacted=(), refused_customers=()) -> tuple[QuestionRanking, ...]:
    """Rank expected primary-objective reduction minus synthetic contact cost.

    No truth distribution or answer table is read here. Missing solver proofs make
    a question unrankable; a timeout is never counted as a beneficial relaxation.
    """
    from flexsetu.optimizer import solve

    scenario = checked_scenario(scenario)
    contacted = set(contacted)
    refused_customers = set(refused_customers)
    questions = _questions(scenario, questions, inactive=contacted,
                           refused_customers=refused_customers)
    orders = {o.id: o for o in scenario.orders}
    if contacted - {q.id for q in questions}:
        raise ValueError("unknown contacted question")
    if refused_customers - {o.customer_id for o in scenario.orders}:
        raise ValueError("unknown refused customer")
    current = _proven_loss(solve(scenario))
    ranked = []
    for question in sorted(questions, key=lambda q: q.id):
        if question.id in contacted or orders[question.order_id].customer_id in refused_customers:
            continue
        expected = Fraction(0)
        rankable = current is not None
        total_weight = sum(o.weight for o in question.outcomes)
        for outcome in question.outcomes:
            if not rankable:
                break
            result = current if outcome.value is None else _proven_loss(
                solve(apply_response(scenario, question, outcome.value))
            )
            if result is None:
                rankable = False
                break
            expected += Fraction(outcome.weight * (current-result), total_weight)
        net = expected-question.contact_cost if rankable else None
        ranked.append(QuestionRanking(
            question=question, current_weighted_unmet=current,
            expected_reduction=float(expected) if rankable else None,
            expected_net_benefit=float(net) if rankable else None,
            net_numerator=net.numerator if rankable else None,
            net_denominator=net.denominator if rankable else None,
            rankable=rankable,
            reason=("Declared synthetic outcome weights; primary optimum proved; hypothetical only."
                    if rankable else "Primary objective was not proved; no benefit claimed."),
        ))
    return tuple(sorted(ranked, key=lambda r: (
        not r.rankable,
        -Fraction(r.net_numerator, r.net_denominator) if r.rankable else Fraction(0),
        r.question.id,
    )))


def elicit(scenario: Scenario, questions, responses: dict[str, QuestionValue], *,
           budget: int = 3, max_per_customer: int = 2,
           policy: Literal["intelligent", "random", "priority"] = "intelligent",
           seed: int = 0) -> ElicitationResult:
    """Run isolated synthetic contacts under a common contact cap.

    Only the selected question's answer is looked up. A response changes a local
    hypothetical preference, never an original order, recorded preference or DB.
    """
    from flexsetu.optimizer import solve

    scenario = checked_scenario(scenario)
    questions = _questions(scenario, questions)
    if type(budget) is not int or not 0 <= budget <= 5:
        raise ValueError("contact budget must be an integer between zero and five")
    if type(max_per_customer) is not int or not 0 <= max_per_customer <= 3:
        raise ValueError("customer contact cap must be between zero and three")
    if policy not in ("intelligent", "random", "priority"):
        raise ValueError("unsupported targeting policy")
    if type(seed) is not int or not 0 <= seed <= 2147483647:
        raise ValueError("invalid targeting seed")
    if not isinstance(responses, dict) or set(responses)-{q.id for q in questions}:
        raise ValueError("unknown synthetic response question")
    orders = {o.id: o for o in scenario.orders}
    rng = random.Random(seed)
    contacts = []
    contacted = set()
    refused = set()
    counts = Counter()
    current = scenario
    stop_reason = "budget_exhausted"
    for _ in range(budget):
        candidates = tuple(q for q in questions if q.id not in contacted
                           and orders[q.order_id].customer_id not in refused
                           and counts[orders[q.order_id].customer_id] < max_per_customer)
        if not candidates:
            stop_reason = "no_eligible_questions"
            break
        if policy == "intelligent":
            ranking = rank_questions(current, candidates)
            if not ranking or not ranking[0].rankable:
                stop_reason = "solver_unresolved"
                break
            if ranking[0].net_numerator <= 0:
                stop_reason = "no_useful_question"
                break
            question = ranking[0].question
        elif policy == "random":
            question = rng.choice(sorted(candidates, key=lambda q: q.id))
        else:
            question = min(candidates, key=lambda q: (
                -orders[q.order_id].priority, orders[q.order_id].created_at, q.id
            ))
        if question.id not in responses:
            raise ValueError("selected question has no explicit synthetic response")
        value = _VALUE.validate_python(responses[question.id])
        current = apply_response(current, question, value)
        customer = orders[question.order_id].customer_id
        counts[customer] += 1
        contacted.add(question.id)
        if value is None:
            refused.add(customer)
        contacts.append(Contact(
            question_id=question.id, order_id=question.order_id, customer_id=customer,
            kind=question.kind, simulated_response=value, refused=value is None,
            contact_cost=question.contact_cost,
        ))
    plan = solve(current)
    loss = _proven_loss(plan)
    return ElicitationResult(
        plan=plan, contacts=tuple(contacts), stop_reason=stop_reason,
        escalation=loss is None or loss > 0 or any(plan.unfulfilled.values()),
        contact_cost=sum(c.contact_cost for c in contacts),
    )


elicitation = elicit
