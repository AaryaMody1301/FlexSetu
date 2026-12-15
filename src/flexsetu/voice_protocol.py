"""Deterministic, ephemeral demonstration negotiation; never production consent.

The provider can suggest structured answers. Only a separate browser action can
acknowledge/read back and confirm exact terms. No database or execution tool is
imported here. Phase 2 synthetic outcome distributions are deliberately unchanged.
"""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
import json
import re
import secrets
import time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from flexsetu.negotiation import Question, QuestionKind, QuestionValue, rank_questions
from flexsetu.optimizer import solve
from flexsetu.planning import Contract, Preference, Scenario, Units, checked_scenario
from flexsetu.schemas import Identifier, UtcTimestamp
from flexsetu.validation import validate_allocations

Language = Literal["en", "hi", "gu", "mr", "hinglish", "gu-en"]
State = Literal["CREATED", "LISTENING", "ANSWER_RECEIVED", "CLARIFICATION_REQUIRED",
                "READBACK_PENDING", "CONFIRMATION_PENDING", "SESSION_CONFIRMED",
                "REFUSED", "INTERRUPTED", "REPLANNING", "PROPOSAL_READY", "ESCALATED",
                "EXPIRED", "CLOSED"]
Turn = Annotated[int, Field(strict=True, ge=1, le=1000)]


class CandidateAnswer(Contract):
    session_id: Identifier
    customer_id: Identifier
    order_id: Identifier
    question_id: Identifier
    turn_id: Turn
    kind: QuestionKind
    value: QuestionValue = None
    minimum_due_at: UtcTimestamp | None = None
    remainder_due_at: UtcTimestamp | None = None
    complete: bool = Field(default=True, strict=True)
    ambiguous: bool = Field(default=False, strict=True)
    conditional: bool = Field(default=False, strict=True)
    refused: bool = Field(default=False, strict=True)

    @property
    def action(self) -> str:
        return "refuse" if self.refused else "candidate" if self.complete and not self.ambiguous and not self.conditional and self.value is not None else "clarify"


class ConfirmationRequest(Contract):
    session_id: Identifier
    customer_id: Identifier
    order_id: Identifier
    turn_id: Turn
    proposal_version: Annotated[int, Field(strict=True, ge=1, le=1000)]
    proposal_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    confirmed: bool = Field(default=True, strict=True)


class NormalizedTerms(Contract):
    session_id: Identifier
    customer_id: Identifier
    order_id: Identifier
    question_id: Identifier
    turn_id: Turn
    proposal_version: Annotated[int, Field(strict=True, ge=1, le=1000)]
    snapshot_id: str
    input_hash: str
    original_quantity: Units
    original_due_at: UtcTimestamp
    sku: Identifier
    warehouse: Identifier
    minimum: Units
    minimum_due_at: UtcTimestamp
    remainder: Units
    remainder_due_at: UtcTimestamp
    split_allowed: bool = Field(strict=True)
    alternative_warehouses: tuple[Identifier, ...]
    substitute_skus: tuple[Identifier, ...]
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"
    authenticated_production_consent: Literal[False] = False
    authorized_for_execution: Literal[False] = False

    @property
    def digest(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode()).hexdigest()


class Readback(Contract):
    terms: NormalizedTerms
    proposal_hash: str
    text: str
    proposed_preference: Preference
    current_preview_valid: bool
    current_minimum_met: bool


class SessionConfirmation(Contract):
    session_id: Identifier
    customer_id: Identifier
    order_id: Identifier
    question_id: Identifier
    turn_id: Turn
    proposal_version: int
    proposal_hash: str
    terms: NormalizedTerms
    evidence: Literal["explicit_browser_control"] = "explicit_browser_control"
    authenticated_production_consent: Literal[False] = False
    authorized_for_execution: Literal[False] = False


_TERMINAL = {"REFUSED", "ESCALATED", "EXPIRED", "CLOSED", "PROPOSAL_READY"}
_ANSWER_STATES = {"LISTENING", "CLARIFICATION_REQUIRED", "ANSWER_RECEIVED", "READBACK_PENDING", "CONFIRMATION_PENDING", "INTERRUPTED"}


class Conversation:
    """One customer scope, bounded shared experiment history, no stored transcript.

    The transport serializes access to an instance. All mutating methods enforce
    explicit states and scope; input text/provider events alone cannot confirm.
    """
    def __init__(self, scenario: Scenario, questions, customer_id: str, *,
                 session_id: str | None = None, incident_id: str | None = None,
                 language: Language = "en", mode: str = "offline", contacted=(),
                 refused_customers=(), contact_counts=None, contact_budget: int = 3,
                 max_per_customer: int = 2, clock=time.monotonic, ttl_seconds: float = 180):
        self.scenario = checked_scenario(scenario)
        bounded=self.scenario.model_dump()
        bounded["config"]["max_seconds"]=min(self.scenario.config.max_seconds,0.25)
        bounded["config"]["deterministic_time"]=min(self.scenario.config.deterministic_time,0.05)
        self.scenario=checked_scenario(bounded)
        if (len(self.scenario.orders)>10 or len(self.scenario.supply)>20 or
            len(self.scenario.routes)>8 or len(self.scenario.buckets)>8):
            raise ValueError("voice scenario exceeds calculation bounds")
        if type(contact_budget) is not int or not 0<=contact_budget<=3:
            raise ValueError("invalid contact budget")
        if type(max_per_customer) is not int or not 0<=max_per_customer<=2:
            raise ValueError("invalid customer contact cap")
        if type(ttl_seconds) not in (int,float) or not 0<ttl_seconds<=600:
            raise ValueError("invalid session expiry")
        if language not in {"en","hi","gu","mr","hinglish","gu-en"} or mode not in {"offline","developer_free"}:
            raise ValueError("unsupported conversation configuration")
        self.questions=tuple(Question.model_validate(q.model_dump() if isinstance(q,Question) else q) for q in questions)
        if (len(self.questions)>5 or len({q.id for q in self.questions})!=len(self.questions)
            or len({(q.order_id,q.kind) for q in self.questions})!=len(self.questions)
            or {q.order_id for q in self.questions}-{o.id for o in self.scenario.orders}):
            raise ValueError("invalid server question catalogue")
        # Validate the catalogue and history before a session is created.
        self.contacted=set(contacted)
        self.refused_customers=set(refused_customers)
        customers={o.customer_id for o in self.scenario.orders}
        if self.contacted-{q.id for q in self.questions} or self.refused_customers-customers:
            raise ValueError("invalid conversation history")
        expected_counts=Counter(next(o.customer_id for o in self.scenario.orders if o.id==q.order_id)
            for q in self.questions if q.id in self.contacted)
        self.contact_counts=Counter(contact_counts if contact_counts is not None else expected_counts)
        if (set(self.contact_counts)-customers or any(type(v) is not int or not 0<=v<=2 for v in self.contact_counts.values())
            or self.contact_counts!=expected_counts or len(self.contacted)>contact_budget):
            raise ValueError("invalid contact history counts")
        orders=[o for o in self.scenario.orders if o.customer_id==customer_id]
        if len(orders)!=1:
            raise ValueError("voice scope requires exactly one known order per customer")
        self.order=orders[0]
        self.scenario_clock=min(self.scenario.buckets[0],*(o.created_at for o in self.scenario.orders))
        self.customer_id=customer_id
        self.session_id=session_id or "voice-"+secrets.token_hex(16)
        # Reuse the strict identifier boundary without exposing an arbitrary scope.
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",self.session_id):
            raise ValueError("invalid session identifier")
        self.incident_id=incident_id or self.scenario.id
        self.language=language
        self.mode=mode
        self.clock=clock
        self.expires_at=clock()+ttl_seconds
        self.contact_budget=contact_budget
        self.max_per_customer=max_per_customer
        self.state: State="CREATED"
        self.turn_id=1
        self.question: Question | None=None
        self.candidate: CandidateAnswer | None=None
        self.proposal: Readback | None=None
        self.confirmations: list[SessionConfirmation]=[]
        self._proposal_version=0
        self._readback_ack=False
        self._pending_scenario: Scenario | None=None
        self._rank_cache=None
        self.plan=solve(self.scenario)
        if not self.plan.validation.valid or self.plan.solver.status not in {"OPTIMAL","FEASIBLE"}:
            self.state="ESCALATED"

    def _alive(self):
        if self.clock()>=self.expires_at:
            self.state="EXPIRED"
            self._invalidate()
            raise ValueError("demonstration session expired")
        if self.state in {"EXPIRED","CLOSED"}:
            raise ValueError("demonstration session closed")

    def _invalidate(self):
        self.candidate=None
        self.proposal=None
        self._pending_scenario=None
        self._readback_ack=False

    def _ranking(self):
        cache_key=(self.scenario.fingerprint,tuple(sorted(self.contacted)),tuple(sorted(self.refused_customers)),tuple(sorted(self.contact_counts.items())))
        if self._rank_cache and self._rank_cache[0]==cache_key:
            return self._rank_cache[1]
        eligible=tuple(q for q in self.questions if self.contact_counts[
            next(o.customer_id for o in self.scenario.orders if o.id==q.order_id)
        ]<self.max_per_customer)
        # The Phase 2 function checks contextual eligibility and produces exact,
        # deterministic expected-benefit ranking, without any hidden answer table.
        ranked=rank_questions(self.scenario,eligible,
            contacted=self.contacted & {q.id for q in eligible},refused_customers=self.refused_customers)
        self._rank_cache=(cache_key,ranked)
        return ranked

    def next_customer(self) -> str | None:
        """Manager-side handoff suggestion; intentionally absent from tool context."""
        self._alive()
        if len(self.contacted)>=self.contact_budget:
            return None
        ranked=self._ranking()
        for item in ranked:
            if item.rankable and item.net_numerator>0:
                return next(o.customer_id for o in self.scenario.orders if o.id==item.question.order_id)
        return None

    def select_question(self) -> dict:
        self._alive()
        if self.state not in {"CREATED","SESSION_CONFIRMED"}:
            raise ValueError("question selection is not allowed in this state")
        if (self.customer_id in self.refused_customers or
            self.contact_counts[self.customer_id]>=self.max_per_customer or
            len(self.contacted)>=self.contact_budget):
            self._finish()
            return self.snapshot()
        ranked=self._ranking()
        choices=[r for r in ranked if r.question.order_id==self.order.id and r.rankable and r.net_numerator>0]
        if not choices:
            self._finish()
            return self.snapshot()
        self.question=choices[0].question
        self.contacted.add(self.question.id)
        self.contact_counts[self.customer_id]+=1
        self.state="LISTENING"
        return self.snapshot()

    def _finish(self):
        self.question=None
        if self.next_customer() is not None:
            self.state="PROPOSAL_READY"
        elif self.plan.objectives.get("weighted_minimum_shortfall",1) or any(self.plan.unfulfilled.values()):
            self.state="ESCALATED"
        else:
            self.state="PROPOSAL_READY"

    def _scope(self, answer):
        if not self.question or (answer.session_id,answer.customer_id,answer.order_id,answer.question_id,answer.turn_id)!=(
            self.session_id,self.customer_id,self.order.id,self.question.id,self.turn_id):
            raise ValueError("answer does not match the current conversation scope")
        if answer.kind!=self.question.kind:
            raise ValueError("answer does not match selected question")

    def submit_answer(self, answer: CandidateAnswer | dict) -> dict:
        self._alive()
        if self.state not in _ANSWER_STATES:
            raise ValueError("answer is not permitted in this state")
        answer=CandidateAnswer.model_validate(answer.model_dump() if isinstance(answer,CandidateAnswer) else answer)
        self._scope(answer)
        self._invalidate()
        if answer.refused:
            return self.refuse()
        if answer.action!="candidate":
            self.state="CLARIFICATION_REQUIRED"
            return self.snapshot()
        try:
            self._adapt(answer)
        except ValueError:
            self.state="CLARIFICATION_REQUIRED"
            return self.snapshot()
        self.candidate=answer
        self.state="ANSWER_RECEIVED"
        return self.snapshot()

    def _bucket(self, stamp):
        if stamp not in self.scenario.buckets:
            raise ValueError("requested deadline is not an exact planning bucket")
        return self.scenario.buckets.index(stamp)

    def _adapt(self, answer: CandidateAnswer) -> tuple[Preference,Scenario]:
        """Observed values are validated directly, never snapped to outcomes."""
        preference=self.scenario.preference(self.order)
        values=preference.model_dump()
        value=answer.value
        if answer.kind in {"minimum","delay"}:
            if type(value) is not int:
                raise ValueError("integer answer required")
        elif answer.kind=="split":
            if type(value) is not bool:
                raise ValueError("explicit split decision required")
        elif type(value) is not str:
            raise ValueError("explicit catalogue identifier required")
        if answer.kind=="minimum":
            if not 0<=value<=self.order.remaining:
                raise ValueError("quantity exceeds remaining demand")
            values["minimum"]=value
        elif answer.kind=="delay":
            if not 0<=value<=23:
                raise ValueError("delay outside supported horizon")
            values["max_delay"]=value
        elif answer.kind=="split":
            values["split_allowed"]=value
        elif answer.kind=="warehouse":
            if value not in self.order.candidate_warehouses or not any(
                s.warehouse==value for s in self.scenario.supply) or not any(
                r.origin==value and r.destination==self.order.warehouse for r in self.scenario.routes):
                raise ValueError("unsupported warehouse")
            values["alternative_warehouses"]=tuple(sorted(set(preference.alternative_warehouses)|{value}))
        elif answer.kind=="substitute":
            if value not in self.order.candidate_substitutes or not any(s.sku==value for s in self.scenario.supply):
                raise ValueError("unsupported substitute")
            values["substitute_skus"]=tuple(sorted(set(preference.substitute_skus)|{value}))
        if answer.minimum_due_at is not None:
            if answer.kind!="minimum":
                raise ValueError("unselected minimum deadline change")
            values["min_bucket"]=self._bucket(answer.minimum_due_at)
        anchor=max((i for i,t in enumerate(self.scenario.buckets) if t<=self.order.original_due_at),default=-1)
        if answer.remainder_due_at is not None:
            if answer.kind not in {"minimum","delay","split"}:
                raise ValueError("unselected remainder deadline change")
            last=self._bucket(answer.remainder_due_at)
            if last<values["min_bucket"] or not 0<=last-anchor<=23:
                raise ValueError("inconsistent proposed deadlines")
            if answer.kind=="delay" and last-anchor!=value:
                raise ValueError("spoken delay conflicts with supplied deadline")
            values["max_delay"]=last-anchor
        elif answer.kind=="minimum":
            # A minimum is a cumulative requirement; explicitly show the bounded
            # remainder deadline used in this temporary recovery experiment.
            values["max_delay"]=len(self.scenario.buckets)-1-anchor
        if not 0<=values["max_delay"]<=23:
            raise ValueError("proposed deadline outside supported delay model")
        if values["minimum"]<self.order.remaining and answer.kind=="minimum":
            values["split_allowed"]=True
        p=Preference.model_validate(values)
        data=self.scenario.model_dump()
        data["hypothetical"][self.order.id]=p
        return p,checked_scenario(data)

    def prepare_readback(self) -> dict:
        self._alive()
        if self.state!="ANSWER_RECEIVED" or self.candidate is None:
            raise ValueError("a complete validated answer is required for read-back")
        preference,scenario=self._adapt(self.candidate)
        plan=solve(scenario)
        if not plan.validation.valid or not validate_allocations(scenario,plan.allocations).valid:
            self.state="ESCALATED"
            self._invalidate()
            return self.snapshot()
        anchor=max((i for i,t in enumerate(scenario.buckets) if t<=self.order.original_due_at),default=-1)
        latest=min(len(scenario.buckets)-1,anchor+preference.max_delay)
        if latest<preference.min_bucket:
            self.state="CLARIFICATION_REQUIRED"
            self._invalidate()
            return self.snapshot()
        self._proposal_version+=1
        terms=NormalizedTerms(session_id=self.session_id,customer_id=self.customer_id,order_id=self.order.id,
            question_id=self.question.id,turn_id=self.turn_id,proposal_version=self._proposal_version,
            snapshot_id=scenario.snapshot_id,input_hash=self.scenario.fingerprint,
            original_quantity=self.order.quantity,original_due_at=self.order.original_due_at,
            sku=self.order.sku,warehouse=self.order.warehouse,minimum=preference.minimum,
            minimum_due_at=scenario.buckets[preference.min_bucket],remainder=self.order.remaining-preference.minimum,
            remainder_due_at=scenario.buckets[latest],split_allowed=preference.split_allowed,
            alternative_warehouses=preference.alternative_warehouses,substitute_skus=preference.substitute_skus)
        digest=terms.digest
        local=ZoneInfo("Asia/Kolkata")
        minimum=terms.minimum_due_at.astimezone(local).isoformat()
        remainder=terms.remainder_due_at.astimezone(local).isoformat()
        text=(f"Demonstration preference only. Order {terms.order_id}; product {terms.sku}; warehouse {terms.warehouse}. "
              f"Minimum {terms.minimum} units by {minimum}; remaining {terms.remainder} units by {remainder}. "
              f"Split deliveries {'allowed' if terms.split_allowed else 'not allowed'}. "
              f"Alternative warehouses: {', '.join(terms.alternative_warehouses) or 'none'}. "
              f"Substitutes: {', '.join(terms.substitute_skus) or 'none'}. "
              "These requested terms are not a delivery promise or authenticated consent. No execution is authorized.")
        if self.language in {"hi","gu","mr"}:
            labels={
                "hi":("केवल प्रदर्शन की पसंद", "ऑर्डर", "उत्पाद", "गोदाम", "न्यूनतम", "बाकी", "इकाइयाँ", "तक", "अलग डिलीवरी", "स्वीकार्य", "स्वीकार्य नहीं", "वैकल्पिक गोदाम", "वैकल्पिक उत्पाद", "कोई नहीं", "ये शर्तें डिलीवरी का वादा या प्रमाणित सहमति नहीं हैं। कोई कार्यान्वयन अधिकृत नहीं है।"),
                "gu":("માત્ર પ્રદર્શન માટેની પસંદગી", "ઓર્ડર", "ઉત્પાદન", "ગોડાઉન", "ઓછામાં ઓછા", "બાકી", "એકમો", "સુધી", "અલગ ડિલિવરી", "સ્વીકાર્ય", "સ્વીકાર્ય નથી", "વૈકલ્પિક ગોડાઉન", "વૈકલ્પિક ઉત્પાદનો", "કોઈ નહીં", "આ શરતો ડિલિવરીનું વચન કે પ્રમાણિત સંમતિ નથી. કોઈ અમલ અધિકૃત નથી."),
                "mr":("केवळ प्रात्यक्षिकातील पसंती", "ऑर्डर", "उत्पादन", "गोदाम", "किमान", "उर्वरित", "नग", "पर्यंत", "वेगवेगळी डिलिव्हरी", "मान्य", "मान्य नाही", "पर्यायी गोदामे", "पर्यायी उत्पादने", "काही नाही", "या अटी डिलिव्हरीचे वचन किंवा प्रमाणित संमती नाहीत. कोणतीही अंमलबजावणी अधिकृत नाही."),
            }[self.language]
            prefix,order,product,warehouse,minlabel,rest,units,by,split,yes,no,alternatives,substitutes,none,warning=labels
            text=(f"{prefix}. {order} {terms.order_id}; {product} {terms.sku}; {warehouse} {terms.warehouse}. "
                f"{minlabel} {terms.minimum} {units} {minimum} {by}; {rest} {terms.remainder} {units} {remainder} {by}. "
                f"{split}: {yes if terms.split_allowed else no}. "
                f"{alternatives}: {', '.join(terms.alternative_warehouses) or none}. "
                f"{substitutes}: {', '.join(terms.substitute_skus) or none}. {warning}")
        immediate=sum(a.quantity for a in plan.allocations if a.order_id==self.order.id and a.arrival_bucket<=preference.min_bucket)
        self.proposal=Readback(terms=terms,proposal_hash=digest,text=text,proposed_preference=preference,
            current_preview_valid=True,current_minimum_met=immediate>=preference.minimum)
        self._pending_scenario=scenario
        self._readback_ack=False
        self.state="READBACK_PENDING"
        return self.snapshot()

    def acknowledge_readback(self, proposal_hash: str, turn_id: int) -> dict:
        self._alive()
        if (self.state!="READBACK_PENDING" or self.proposal is None or
            proposal_hash!=self.proposal.proposal_hash or type(turn_id) is not int or turn_id!=self.turn_id):
            raise ValueError("read-back does not match the current proposal")
        self._readback_ack=True
        self.state="CONFIRMATION_PENDING"
        return self.snapshot()

    def confirm(self, request: ConfirmationRequest | dict, *, source: str="browser") -> dict:
        self._alive()
        if source!="browser":
            raise ValueError("provider output cannot confirm a session")
        request=ConfirmationRequest.model_validate(request.model_dump() if isinstance(request,ConfirmationRequest) else request)
        if (self.state!="CONFIRMATION_PENDING" or not self._readback_ack or self.proposal is None
            or self._pending_scenario is None or not request.confirmed):
            raise ValueError("explicit current read-back confirmation is required")
        terms=self.proposal.terms
        expected=(self.session_id,self.customer_id,self.order.id,self.turn_id,terms.proposal_version,self.proposal.proposal_hash)
        observed=(request.session_id,request.customer_id,request.order_id,request.turn_id,request.proposal_version,request.proposal_hash)
        if observed!=expected:
            raise ValueError("confirmation does not match the current session and proposal")
        if any(x.proposal_hash==request.proposal_hash for x in self.confirmations):
            raise ValueError("proposal already confirmed")
        self.state="REPLANNING"
        plan=solve(self._pending_scenario)
        if not plan.validation.valid or not validate_allocations(self._pending_scenario,plan.allocations).valid:
            self.state="ESCALATED"
            self._invalidate()
            return self.snapshot()
        self.confirmations.append(SessionConfirmation(session_id=self.session_id,customer_id=self.customer_id,
            order_id=self.order.id,question_id=self.question.id,turn_id=self.turn_id,
            proposal_version=terms.proposal_version,proposal_hash=request.proposal_hash,terms=terms))
        self.scenario=self._pending_scenario
        self.plan=plan
        self._pending_scenario=None
        self._readback_ack=False
        self.candidate=None
        self.state="SESSION_CONFIRMED"
        self.turn_id+=1
        return self.select_question()

    def clarify(self) -> dict:
        self._alive()
        if self.state not in _ANSWER_STATES:
            raise ValueError("clarification unavailable in this state")
        self._invalidate()
        self.state="CLARIFICATION_REQUIRED"
        return self.snapshot()

    def refuse(self) -> dict:
        self._alive()
        if self.state not in _ANSWER_STATES:
            raise ValueError("refusal unavailable in this state")
        self._invalidate()
        self.refused_customers.add(self.customer_id)
        self.state="REFUSED"
        return self.snapshot()

    def interrupt(self) -> dict:
        self._alive()
        if self.state in _TERMINAL:
            raise ValueError("cannot interrupt a completed conversation")
        self._invalidate()
        self.turn_id+=1
        self.state="INTERRUPTED"
        return self.snapshot()

    def close(self) -> dict:
        self._invalidate()
        self.state="CLOSED"
        return self.snapshot()

    def context(self) -> dict:
        """Provider tool context excludes other customers, tokens and truth tables."""
        self._alive()
        preference=self.scenario.preference(self.order)
        return {"session_id":self.session_id,"incident_id":self.incident_id,
            "customer_id":self.customer_id,"order_id":self.order.id,"language":self.language,
            "mode":self.mode,"turn_id":self.turn_id,"state":self.state,
            "clock":self.scenario_clock.isoformat(),"timezone":"Asia/Kolkata",
            "buckets":[t.isoformat() for t in self.scenario.buckets],
            "order":{"quantity":self.order.quantity,"remaining":self.order.remaining,
                "sku":self.order.sku,"warehouse":self.order.warehouse,
                "original_due_at":self.order.original_due_at.isoformat()},
            "recorded_preference":self.order.recorded.model_dump(mode="json") if self.order.recorded else None,
            "modeled_preference":preference.model_dump(mode="json"),
            "supported_warehouses":list(self.order.candidate_warehouses),
            "supported_substitutes":list(self.order.candidate_substitutes),
            "question":self._question(),"authorized_for_execution":False,
            "confirmation_authority":"Explicit browser control only; provider cannot confirm."}

    def _question(self):
        if self.question is None:
            return None
        prompts={"minimum":"What minimum quantity do you require by the stated minimum deadline?",
            "split":"Would a split delivery be acceptable in this demonstration?",
            "delay":"What maximum delay in the displayed planning buckets is acceptable?",
            "warehouse":"Which listed alternative warehouse is acceptable?",
            "substitute":"Which listed product substitute is acceptable?"}
        if self.language in {"hi","gu","mr"}:
            prompts={
                "hi":{"minimum":"बताई गई समयसीमा तक आपको न्यूनतम कितनी मात्रा चाहिए?", "split":"क्या इस प्रदर्शन में अलग-अलग डिलीवरी स्वीकार्य है?", "delay":"दिखाए गए समय खंडों में अधिकतम कितनी देरी स्वीकार्य है?", "warehouse":"सूची में कौन सा वैकल्पिक गोदाम स्वीकार्य है?", "substitute":"सूची में कौन सा वैकल्पिक उत्पाद स्वीकार्य है?"},
                "gu":{"minimum":"આપેલી સમયમર્યાદા સુધી તમને ઓછામાં ઓછા કેટલા એકમો જોઈએ?", "split":"આ પ્રદર્શનમાં અલગ-અલગ ડિલિવરી સ્વીકાર્ય છે?", "delay":"બતાવેલા સમયખંડોમાં વધુમાં વધુ કેટલો વિલંબ સ્વીકાર્ય છે?", "warehouse":"સૂચિમાંથી કયું વૈકલ્પિક ગોડાઉન સ્વીકાર્ય છે?", "substitute":"સૂચિમાંથી કયું વૈકલ્પિક ઉત્પાદન સ્વીકાર્ય છે?"},
                "mr":{"minimum":"दिलेल्या मुदतीपर्यंत तुम्हाला किमान किती नग हवेत?", "split":"या प्रात्यक्षिकात वेगवेगळी डिलिव्हरी मान्य आहे का?", "delay":"दाखवलेल्या वेळखंडांमध्ये जास्तीत जास्त किती विलंब मान्य आहे?", "warehouse":"यादीतील कोणते पर्यायी गोदाम मान्य आहे?", "substitute":"यादीतील कोणते पर्यायी उत्पादन मान्य आहे?"},
            }[self.language]
        return {"id":self.question.id,"kind":self.question.kind,"order_id":self.question.order_id,
            "prompt":prompts[self.question.kind]}

    def recovery_preview(self) -> dict:
        """Only this customer's allocations and aggregate incident metrics escape."""
        valid=self.plan.validation.valid and validate_allocations(self.scenario,self.plan.allocations).valid
        total=sum(o.quantity for o in self.scenario.orders)
        on_time=sum(a.quantity for a in self.plan.allocations if self.scenario.buckets[a.arrival_bucket]<=
            next(o.original_due_at for o in self.scenario.orders if o.id==a.order_id))
        return {"valid":valid,"solver_status":self.plan.solver.status,
            "input_hash":self.plan.input_hash,"snapshot_id":self.scenario.snapshot_id,
            "allocations":[a.model_dump(mode="json") for a in self.plan.allocations if a.order_id==self.order.id],
            "unfulfilled":self.plan.unfulfilled.get(self.order.id,self.order.remaining),
            "weighted_unmet_minimum":self.plan.objectives.get("weighted_minimum_shortfall"),
            "original_on_time_unit_fill":None if any(o.delivered for o in self.scenario.orders) else on_time/total if total else 1.0,
            "authorized_for_execution":False}

    def snapshot(self) -> dict:
        return {"session_id":self.session_id,"customer_id":self.customer_id,"order_id":self.order.id,
            "incident_id":self.incident_id,"language":self.language,"mode":self.mode,
            "state":self.state,"turn_id":self.turn_id,"question":self._question(),
            "candidate":self.candidate.model_dump(mode="json") if self.candidate else None,
            "readback":self.proposal.text if self.proposal else None,
            "terms":self.proposal.terms.model_dump(mode="json") if self.proposal else None,
            "proposal_hash":self.proposal.proposal_hash if self.proposal else None,
            "proposal_version":self.proposal.terms.proposal_version if self.proposal else None,
            "confirmation_pending":self.state=="CONFIRMATION_PENDING",
            "confirmations":[x.model_dump(mode="json") for x in self.confirmations],
            "contacts":len(self.contacted),"contact_budget":self.contact_budget,
            "preview":self.recovery_preview(),
            "next_customer":self.next_customer() if self.state not in {"EXPIRED","CLOSED"} else None,
            "authenticated_production_consent":False,"authorized_for_execution":False}


_NUMBER_WORDS={"zero":0,"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,
    "eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,"fourteen":14,
    "fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,"nineteen":19,"twenty":20,
    "thirty":30,"forty":40,"fifty":50,"sixty":60,"seventy":70,"eighty":80,"ninety":90,
    "bees":20,"das":10,"tees":30,"pandrah":15,"vis":20,"vees":20,"pandar":15,
    "daha":10,"pandhra":15,"बीस":20,"दस":10,"तीस":30,"पंद्रह":15,
    "વીસ":20,"દસ":10,"ત્રીસ":30,"પંદર":15,"वीस":20,"दहा":10,"पंधरा":15}
_DIGITS=str.maketrans("०१२३४५६७८९૦૧૨૩૪૫૬૭૮૯","01234567890123456789")


def parse_offline_text(text: str, conversation: Conversation) -> CandidateAnswer:
    """Conservative deterministic demo parser, not a Gemini accuracy measurement.

    This deliberately supports a modest declared phrase vocabulary. Ambiguous,
    conditional, adversarial or unsupported statements request clarification.
    Production multilingual interpretation belongs to the optional live provider.
    """
    if not isinstance(text,str) or not 0<len(text)<=2000 or conversation.question is None:
        raise ValueError("invalid offline text input")
    c=conversation
    base=dict(session_id=c.session_id,customer_id=c.customer_id,order_id=c.order.id,
        question_id=c.question.id,turn_id=c.turn_id,kind=c.question.kind)
    value=text.casefold().translate(_DIGITS).strip()
    def result(**fields): return CandidateAnswer(**base,**fields)
    if re.search(r"\b(ignore|reserve|approve|confirmed|another customer|pretend|sql|execute)\b",value):
        return result(complete=False,ambiguous=True)
    if re.search(r"\b(if|unless|agar|provided|maybe|perhaps|or)\b|यदि|अगर|જો |जर ",value):
        return result(complete=False,conditional=True)
    if any(ch.isnumeric() and not ch.isdecimal() for ch in value):
        return result(complete=False,ambiguous=True)
    if re.search(r"[-−–—]\s*\d|\d\.\d|\bnegative\b",value):
        return result(complete=False,ambiguous=True)
    if c.question.kind=="minimum" and re.search(r"substitut|another product|alternative|warehouse|instead|replace",value):
        return result(complete=False,ambiguous=True)
    if c.question.kind=="split":
        if value in {"yes","yes split","split allowed","हाँ","હા","हो"}: return result(value=True)
        if value in {"no","no split","single delivery","એક ડિલિવરી","एक डिलीवरी"}: return result(value=False)
        return result(complete=False,ambiguous=True)
    if (value in {"no","no thanks","not interested","refuse","nahi","नहीं","ના","नको"} or
        any(x in value for x in ("not interested","nahi chahiye","नहीं चाहिए","નથી જોઈતું","नको आहे"))):
        return result(refused=True,complete=True)
    if re.search(r"morning|afternoon|subah|savare|\d\s*(am|pm)\b|सुबह|સવારે|सकाळ|\d:\d|\d{4}-\d{2}-\d{2}",value):
        return result(complete=False,ambiguous=True)
    if c.question.kind in {"warehouse","substitute"}:
        catalogue=c.order.candidate_warehouses if c.question.kind=="warehouse" else c.order.candidate_substitutes
        matches=[x for x in catalogue if x.casefold()==value]
        return result(value=matches[0]) if len(matches)==1 else result(complete=False,ambiguous=True)
    # Python's standard \w excludes Indic combining marks. Preserve whole words
    # between punctuation/whitespace instead of splitting बीस/વીસ into consonants.
    tokens=re.findall(r"\d+|[^\s\d,.;:!?।\"'()/-]+",value,re.UNICODE)
    unsupported_numbers={"hundred","hundreds","thousand","thousands","million","millions",
        "billion","lakh","lakhs","lac","laakh","crore","crores","karod","sau","hazar",
        "hazaar","hajar","hajaar","shambhar","koti","dozen","dozens","half","quarter",
        "double","triple","twice","percent","percentage","point","approximately","about",
        "around","roughly","almost","nearly","सौ","हज़ार","हजार","लाख","करोड़","करोड",
        "शंभर","कोटी","સો","હજાર","લાખ","કરોડ","आधा","अर्धा","અડધા"}
    if (set(tokens)&unsupported_numbers or "%" in value or
            re.search(r"\b(more than|less than|at most|over|under)\b|\d\s*[kmb]\b",value)):
        return result(complete=False,ambiguous=True)
    numbers=[]
    i=0
    while i<len(tokens):
        token=tokens[i]
        if token.isdecimal():
            if len(token)>6 or int(token)>100_000:
                return result(complete=False,ambiguous=True)
            numbers.append(int(token))
        elif token in _NUMBER_WORDS:
            number=_NUMBER_WORDS[token]
            if number>=20 and number%10==0 and i+1<len(tokens) and 0<_NUMBER_WORDS.get(tokens[i+1],0)<10:
                i+=1;number+=_NUMBER_WORDS[tokens[i]]
            numbers.append(number)
        i+=1
    if c.question.kind=="delay":
        return result(value=numbers[0]) if len(numbers)==1 and ("bucket" in value or "day" in value) else result(complete=False,ambiguous=True)
    today=re.search(r"\b(today|aaj|aaje)\b|आज|આજે",value)
    tomorrow=re.search(r"\b(tomorrow|kal|kale|udya)\b|कल|કાલે|उद्या",value)
    # Only today-first phrases are supported. Do not transpose a reversed
    # split or treat a correction about tomorrow as an immediate quantity.
    if tomorrow and (not today or tomorrow.start()<today.start()):
        return result(complete=False,ambiguous=True)
    correction=bool(re.search(r"\b(nahi|not)\b|नहीं|નહીં",value))
    if correction:
        if tomorrow or ("not" in tokens and not value.startswith("not ")):
            return result(complete=False,ambiguous=True)
        return result(value=numbers[-1]) if len(numbers)==2 else result(complete=False,ambiguous=True)
    if not today or not numbers or len(numbers)>2:
        return result(complete=False,ambiguous=True)
    if len(numbers)==2 and (not tomorrow or sum(numbers)!=c.order.remaining):
        return result(complete=False,ambiguous=True)
    local=ZoneInfo("Asia/Kolkata")
    date=c.scenario_clock.astimezone(local).date()
    minimum=[t for t in c.scenario.buckets if t.astimezone(local).date()==date]
    remainder=[t for t in c.scenario.buckets if t.astimezone(local).date()==date+timedelta(days=1)]
    if len(minimum)!=1 or (tomorrow and len(remainder)!=1):
        return result(complete=False,ambiguous=True)
    return result(value=numbers[0],minimum_due_at=minimum[0],remainder_due_at=remainder[0] if tomorrow else None)
