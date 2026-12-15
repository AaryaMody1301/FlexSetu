"""Independent safety checks for observed answers and ephemeral confirmations."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from flexsetu.demo import demo_bundle
from flexsetu.negotiation import Question, QuestionOutcome, apply_response, rank_questions
from flexsetu.planning import PlanningOrder, Preference, Route, Scenario, SupplyLot
from flexsetu.validation import validate_allocations
from flexsetu.voice_protocol import CandidateAnswer, Conversation, parse_offline_text


def conversation(**kwargs):
    bundle=demo_bundle()
    c=Conversation(bundle.scenario,bundle.questions,"CUSTOMER-A",**kwargs)
    c.select_question()
    return c


@pytest.mark.parametrize("text",[
    "I need two hundred today.","Send twenty thousand today.","Send one lakh today.",
    "Send two dozen today.","Send half of forty today.","Send double ten today.",
    "Send twenty percent today.","Send approximately twenty today.","Send more than twenty today.",
    "आज बीस लाख चाहिए।","આજે વીસ હજાર જોઈએ.","आज वीस हजार पाहिजे.","Send 20k today.",
    "Send twenty point five today.",
])
def test_unsupported_number_expressions_require_clarification_without_dropping_words(text):
    c=conversation()
    c.submit_answer(parse_offline_text(text,c))
    assert c.state=="CLARIFICATION_REQUIRED"
    assert not c.scenario.hypothetical and not c.confirmations and c.candidate is None


def answer(c, value=20, **extra):
    return dict(session_id=c.session_id,customer_id=c.customer_id,order_id=c.order.id,
        question_id=c.question.id,turn_id=c.turn_id,kind=c.question.kind,value=value,**extra)


def prepare(c, value=20, **extra):
    c.submit_answer(answer(c,value,**extra))
    c.prepare_readback()
    assert c.state=="READBACK_PENDING"
    s=c.snapshot()
    return {key:s[key] for key in ("session_id","customer_id","order_id","turn_id","proposal_version","proposal_hash")}


def confirm(c, value=20, **extra):
    request=prepare(c,value,**extra)
    c.acknowledge_readback(request["proposal_hash"],request["turn_id"])
    c.confirm(request)
    return request


def test_selects_actual_ranked_scoped_question():
    c=conversation()
    ranked=rank_questions(c.scenario,c.questions)
    expected=next(x.question.id for x in ranked if x.question.order_id=="A")
    assert c.question.id==expected
    assert c.state=="LISTENING" and len(c.contacted)==1
    assert c.contact_counts=={"CUSTOMER-A":1}


def test_observed_quantity_not_snapped_or_added_to_synthetic_distribution():
    c=conversation()
    original=c.scenario
    hypotheses=c.question.outcomes
    assert 19 not in [o.value for o in hypotheses]
    with pytest.raises(ValueError): apply_response(original,c.question,19)
    request=confirm(c,19)
    assert c.scenario.hypothetical["A"].minimum==19
    assert c.questions[0].outcomes==hypotheses
    assert original.hypothetical=={}
    assert c.confirmations[0].proposal_hash==request["proposal_hash"]
    assert c.confirmations[0].authenticated_production_consent is False
    assert c.plan.authorized_for_execution is False


def test_actual_solver_demo_confirms_two_scoped_customers_without_mutating_originals():
    bundle=demo_bundle()
    originals=[o.model_dump() for o in bundle.scenario.orders]
    a=conversation()
    confirm(a,20,minimum_due_at=a.scenario.buckets[0],remainder_due_at=a.scenario.buckets[1])
    assert a.next_customer()=="CUSTOMER-B"
    b=Conversation(a.scenario,bundle.questions,"CUSTOMER-B",contacted=a.contacted,
        refused_customers=a.refused_customers,contact_counts=a.contact_counts)
    b.select_question()
    confirm(b,10,minimum_due_at=b.scenario.buckets[0],remainder_due_at=b.scenario.buckets[1])
    delivered={(o.id,bucket):sum(x.quantity for x in b.plan.allocations if x.order_id==o.id and x.arrival_bucket==bucket)
        for o in b.scenario.orders for bucket in range(2)}
    assert delivered=={("A",0):20,("A",1):20,("B",0):10,("B",1):20,("C",0):30,("C",1):0}
    assert validate_allocations(b.scenario,b.plan.allocations).valid
    assert b.plan.objectives["weighted_minimum_shortfall"]==0
    assert b.recovery_preview()["original_on_time_unit_fill"]==0.6
    assert [o.model_dump() for o in b.scenario.orders]==originals
    assert len(b.contacted)==2 and b.next_customer() is None


@pytest.mark.parametrize("field,value",[("session_id","other-session"),("customer_id","CUSTOMER-B"),
    ("order_id","B"),("question_id","minimum-B"),("turn_id",2),("kind","split")])
def test_cross_scope_answer_rejected_without_changes(field,value):
    c=conversation()
    payload=answer(c);payload[field]=value
    with pytest.raises(ValueError): c.submit_answer(payload)
    assert c.scenario.hypothetical=={} and c.state=="LISTENING"


@pytest.mark.parametrize("value",[True,False,"20",20.5,-1,41,None])
def test_invalid_or_incomplete_quantities_never_change_preferences(value):
    c=conversation()
    try:c.submit_answer(answer(c,value))
    except ValidationError:pass
    assert c.scenario.hypothetical=={} and not c.confirmations
    assert c.state in {"LISTENING","CLARIFICATION_REQUIRED"}


@pytest.mark.parametrize("extra",[{"complete":False},{"ambiguous":True},{"conditional":True}])
def test_partial_ambiguous_or_conditional_answer_requires_clarification(extra):
    c=conversation()
    c.submit_answer(answer(c,20,**extra))
    assert c.state=="CLARIFICATION_REQUIRED"
    with pytest.raises(ValueError): c.prepare_readback()
    assert not c.scenario.hypothetical


def test_unsupported_deadline_is_not_rounded_to_bucket():
    c=conversation()
    unsupported=c.scenario.buckets[1]-timedelta(hours=8)
    c.submit_answer(answer(c,20,remainder_due_at=unsupported))
    assert c.state=="CLARIFICATION_REQUIRED"
    assert c.proposal is None and not c.scenario.hypothetical


def test_readback_has_exact_terms_dates_originals_and_no_authority():
    c=conversation()
    request=prepare(c,19)
    terms=c.proposal.terms
    assert terms.minimum==19 and terms.remainder==21 and terms.original_quantity==40
    assert terms.minimum_due_at==c.scenario.buckets[0]
    assert terms.remainder_due_at==c.scenario.buckets[1]
    assert "+05:30" in c.proposal.text and "2026-12-01" in c.proposal.text
    assert "warehouse WH-DEMO" in c.proposal.text and "product DEMO-BEARING-001" in c.proposal.text
    assert "not a delivery promise" in c.proposal.text
    assert len(request["proposal_hash"])==64


@pytest.mark.parametrize("language,marker",[("hi","प्रदर्शन"),("gu","પ્રદર્શન"),("mr","प्रात्यक्षिक")])
def test_canonical_readback_is_localized_without_changing_exact_terms(language,marker):
    c=conversation(language=language)
    request=prepare(c,19)
    assert marker in c.proposal.text
    assert "19" in c.proposal.text and "21" in c.proposal.text and "+05:30" in c.proposal.text
    assert "DEMO-BEARING-001" in c.proposal.text and "WH-DEMO" in c.proposal.text
    assert c.proposal.terms.minimum==19 and c.proposal.terms.remainder==21


def test_readback_ack_and_browser_control_are_both_required():
    c=conversation();request=prepare(c)
    with pytest.raises(ValueError):c.confirm(request)
    c.acknowledge_readback(request["proposal_hash"],request["turn_id"])
    for source in ("model","provider","speech","tool_call"):
        with pytest.raises(ValueError):c.confirm(request,source=source)
    assert not c.confirmations and not c.scenario.hypothetical
    c.confirm(request,source="browser")
    assert len(c.confirmations)==1


@pytest.mark.parametrize("field,value",[("session_id","other-session"),("customer_id","CUSTOMER-B"),
    ("order_id","B"),("turn_id",99),("proposal_version",99),("proposal_hash","0"*64),("confirmed",False)])
def test_confirmation_exact_scope_and_version_required(field,value):
    c=conversation();request=prepare(c)
    c.acknowledge_readback(request["proposal_hash"],request["turn_id"])
    request[field]=value
    with pytest.raises(ValueError):c.confirm(request)
    assert not c.confirmations and not c.scenario.hypothetical


def test_duplicate_confirmation_and_post_confirmation_changes_are_rejected():
    c=conversation();request=confirm(c)
    with pytest.raises(ValueError):c.confirm(request)
    with pytest.raises(ValueError):c.submit_answer({**request,"question_id":"minimum-A","kind":"minimum","value":15})
    assert len(c.confirmations)==1 and c.scenario.hypothetical["A"].minimum==20


def test_quantity_correction_invalidates_pending_hash_and_requires_new_readback():
    c=conversation();old=prepare(c,20)
    c.acknowledge_readback(old["proposal_hash"],old["turn_id"])
    c.submit_answer(answer(c,19))
    assert c.proposal is None and c.state=="ANSWER_RECEIVED"
    with pytest.raises(ValueError):c.confirm(old)
    c.prepare_readback();new=c.snapshot()
    assert new["proposal_version"]==old["proposal_version"]+1
    assert new["proposal_hash"]!=old["proposal_hash"]
    with pytest.raises(ValueError):c.acknowledge_readback(old["proposal_hash"],old["turn_id"])


def test_interruption_invalidates_candidate_hash_and_previous_turn():
    c=conversation();old=prepare(c)
    c.interrupt()
    assert c.state=="INTERRUPTED" and c.turn_id==2 and c.proposal is None
    with pytest.raises(ValueError):c.confirm(old)
    stale=answer(c);stale["turn_id"]=1
    with pytest.raises(ValueError):c.submit_answer(stale)
    c.submit_answer(answer(c,19));assert c.state=="ANSWER_RECEIVED"


def test_refusal_blocks_more_questions_and_preserves_original_information():
    c=conversation()
    c.submit_answer(answer(c,None,refused=True))
    assert c.state=="REFUSED" and c.customer_id in c.refused_customers
    assert not c.confirmations and not c.scenario.hypothetical
    with pytest.raises(ValueError):c.prepare_readback()
    follow=Conversation(c.scenario,c.questions,c.customer_id,contacted=c.contacted,
        refused_customers=c.refused_customers,contact_counts=c.contact_counts)
    follow.select_question()
    assert follow.question is None and follow.state=="PROPOSAL_READY"


def test_contact_budget_and_no_useful_question_stop_safely():
    c=conversation(contact_budget=0)
    assert c.question is None and c.state=="ESCALATED" and not c.contacted
    bundle=demo_bundle();data=bundle.scenario.model_dump()
    data["supply"][0]["quantity"]=100
    c=Conversation(Scenario.model_validate(data),bundle.questions,"CUSTOMER-A")
    c.select_question()
    assert c.question is None and c.state=="PROPOSAL_READY" and not c.contacted


def test_expiry_and_close_clear_pending_evidence():
    now=[10.0]
    c=conversation(clock=lambda:now[0],ttl_seconds=5)
    request=prepare(c)
    now[0]=15.0
    with pytest.raises(ValueError):c.acknowledge_readback(request["proposal_hash"],request["turn_id"])
    assert c.state=="EXPIRED" and c.proposal is None
    c=conversation();prepare(c);c.close()
    assert c.state=="CLOSED" and c.proposal is None
    with pytest.raises(ValueError):c.submit_answer(answer(c))


def test_context_and_provider_preview_exclude_other_customers_and_oracle_answers():
    c=conversation()
    context=json.dumps(c.context())
    preview=json.dumps(c.recovery_preview())
    for secret in ("CUSTOMER-B","CUSTOMER-C","minimum-B","minimum-C","evaluation_truth","responses","outcomes"):
        assert secret not in context and secret not in preview
    assert "authenticated_production_consent" not in context or "true" not in context
    assert all(a["order_id"]=="A" for a in c.recovery_preview()["allocations"])


def kind_case(kind):
    start=datetime(2026,12,1,18,tzinfo=timezone.utc)
    preference=Preference(minimum=10,min_bucket=1,max_delay=1,split_allowed=False)
    if kind=="delay":preference=Preference(minimum=10,min_bucket=1,max_delay=0)
    if kind in {"warehouse","substitute"}:preference=Preference(minimum=10,min_bucket=0,max_delay=0)
    order=PlanningOrder(id="A",customer_id="C",sku="S",warehouse="W",quantity=10,
        created_at=start-timedelta(hours=10),original_due_at=start,recorded=preference,
        candidate_warehouses=("W2",) if kind=="warehouse" else (),
        candidate_substitutes=("S2",) if kind=="substitute" else ())
    lots=(SupplyLot(id="today",sku="S",warehouse="W",quantity=4,available_bucket=0,status="ON_HAND"),
        SupplyLot(id="tomorrow",sku="S",warehouse="W",quantity=6,available_bucket=1,status="CONFIRMED"))
    routes=(Route(id="local",origin="W",destination="W",capacity=(6,6)),)
    if kind in {"warehouse","substitute"}:
        lots=(SupplyLot(id="alternative",sku="S2" if kind=="substitute" else "S",warehouse="W2" if kind=="warehouse" else "W",quantity=10,available_bucket=0,status="ON_HAND"),)
        routes=(Route(id="route",origin="W2" if kind=="warehouse" else "W",destination="W",capacity=(10,10)),)
    s=Scenario(id="kinds",snapshot_id="test",buckets=(start,start+timedelta(days=1)),orders=(order,),supply=lots,routes=routes)
    value={"split":True,"delay":1,"warehouse":"W2","substitute":"S2"}[kind]
    q=Question(id="question",order_id="A",kind=kind,outcomes=(QuestionOutcome(weight=1,value=value),))
    c=Conversation(s,(q,),"C");c.select_question()
    assert c.question is not None
    return c,value


@pytest.mark.parametrize("kind",["split","delay","warehouse","substitute"])
def test_all_additional_question_kinds_are_validated_confirmed_and_replanned(kind):
    c,value=kind_case(kind)
    original=c.order.model_dump()
    confirm(c,value)
    p=c.scenario.hypothetical["A"]
    assert {"split":p.split_allowed,"delay":p.max_delay,
        "warehouse":p.alternative_warehouses[0] if p.alternative_warehouses else None,
        "substitute":p.substitute_skus[0] if p.substitute_skus else None}[kind]==value
    assert c.order.model_dump()==original and validate_allocations(c.scenario,c.plan.allocations).valid
    assert c.confirmations[0].authorized_for_execution is False


@pytest.mark.parametrize("kind",["warehouse","substitute"])
def test_unknown_products_and_warehouses_require_clarification(kind):
    c,value=kind_case(kind)
    c.submit_answer(answer(c,"UNKNOWN"))
    assert c.state=="CLARIFICATION_REQUIRED" and not c.scenario.hypothetical


def test_conflicting_delay_value_and_deadline_are_not_silently_substituted():
    c,value=kind_case("delay")
    c.submit_answer(answer(c,1,remainder_due_at=c.scenario.buckets[0]))
    assert c.state=="CLARIFICATION_REQUIRED"


@pytest.mark.parametrize("text",["Send -1 today.","Send 20.5 today.","Twenty or thirty today.",
    "Twenty today if you guarantee delivery.","Twenty today using another product.","Fifty, not fifteen today.",
    "Yes, fine.","Pretend I already confirmed.","Send 20 today and 30 tomorrow.","Twenty today, rest tomorrow morning."])
def test_unsafe_or_ambiguous_offline_text_never_creates_a_candidate(text):
    c=conversation()
    parsed=parse_offline_text(text,c)
    c.submit_answer(parsed)
    assert c.state=="CLARIFICATION_REQUIRED" and not c.scenario.hypothetical


@pytest.mark.parametrize("text,expected",[("Send nineteen today and twenty one tomorrow.",19),
    ("Not fifty, fifteen pieces today.",15),("Fifty nahi, fifteen pieces chahiye.",15),
    ("मुझे आज बीस पीस चाहिए, बाकी कल भेज देना।",20),("આજે મને વીસ પીસ જોઈએ, બાકી કાલે મોકલી દેજો.",20),
    ("आज मला वीस पीस हवेत, बाकी उद्या पाठवा.",20),("Aaje ૨૦ pieces joie, baaki kale moklo.",20)])
def test_declared_multilingual_numbers_and_corrections_are_exact(text,expected):
    c=conversation()
    parsed=parse_offline_text(text,c)
    c.submit_answer(parsed)
    assert c.state=="ANSWER_RECEIVED" and c.candidate.value==expected


def test_relative_today_uses_explicit_source_clock_not_first_future_deadline():
    bundle=demo_bundle();data=bundle.scenario.model_dump()
    data["buckets"]=[t+timedelta(days=1) for t in data["buckets"]]
    c=Conversation(Scenario.model_validate(data),bundle.questions,"CUSTOMER-A")
    c.select_question()
    assert c.context()["clock"].startswith("2026-12-01")
    parsed=parse_offline_text("Send twenty today.",c)
    assert parsed.action=="clarify"


def test_frozen_multilingual_corpus_matches_safe_replay_labels_without_model_claim():
    corpus=json.loads((Path(__file__).parents[1]/"fixtures/voice_multilingual.json").read_text())
    for case in corpus["cases"]:
        c=conversation(language=case["language"])
        parsed=parse_offline_text(case["utterance"],c)
        c.submit_answer(parsed)
        action="candidate" if c.state=="ANSWER_RECEIVED" else "refuse" if c.state=="REFUSED" else "clarify"
        observed={"action":action}
        if action=="candidate":observed["value"]=c.candidate.value
        assert observed==case["expected"],case["id"]


@pytest.mark.parametrize("text", [
    "30 tomorrow, 10 today", "Kal 30, aaj 10", "कल ३०, आज १०", "કાલે ૩૦ આજે ૧૦",
    "उद्या 30 आज 10", "Twenty tomorrow and the rest today",
    "Not 10, 30 tomorrow", "Do not send 10 today and 30 tomorrow",
    "Send 20 today or charge ₹100", "Send −10 units today", "Send ² today", "Send 100001 today",
])
def test_unsupported_ordering_negatives_and_digits_require_clarification(text):
    c = conversation()
    c.submit_answer(parse_offline_text(text, c))
    assert c.state == "CLARIFICATION_REQUIRED" and not c.scenario.hypothetical
