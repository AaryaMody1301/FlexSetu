"""Reproducible voice experiments; replay metrics never claim Gemini accuracy."""
import asyncio
from importlib import metadata
from importlib.resources import files
import json

from flexsetu.config import VoiceSettings
from flexsetu.demo import demo_bundle
from flexsetu.simulation import evaluate_metrics
from flexsetu.voice_protocol import Conversation, ConfirmationRequest, parse_offline_text


def status():
    settings=VoiceSettings.from_env()
    versions={}
    for name in ("google-adk","google-genai"):
        try:versions[name]=metadata.version(name)
        except metadata.PackageNotFoundError:versions[name]=None
    return {"mode":settings.mode,"model":settings.model,"sdk_versions":versions,
        "live_enabled":settings.provider_enabled(),"live_acceptance_verified":False,
        "account_eligibility":"operator attestation required; application limits are not a billing guarantee",
        "authorized_for_execution":False}


def demo(refusal=False):
    bundle=demo_bundle(); scenario=bundle.scenario
    contacted=();refused=();counts={};evidence=[]
    original=[o.model_dump(mode="json") for o in scenario.orders]
    utterances={"CUSTOMER-A":"Send me twenty today and the remaining twenty tomorrow.",
        "CUSTOMER-B":"Send ten today and twenty tomorrow."}
    for customer in ("CUSTOMER-A","CUSTOMER-B"):
        c=Conversation(scenario,bundle.questions,customer,session_id="replay-"+customer,
            contacted=contacted,refused_customers=refused,contact_counts=counts)
        c.select_question()
        question=c.snapshot()["question"]
        answer=parse_offline_text("no thanks" if refusal else utterances[customer],c)
        c.submit_answer(answer)
        row={"customer_id":customer,"question":question,"candidate":answer.model_dump(mode="json")}
        if c.state=="ANSWER_RECEIVED":
            c.prepare_readback();row["readback"]=c.snapshot()["readback"]
            proposal=c.proposal
            c.acknowledge_readback(proposal.proposal_hash,c.turn_id)
            c.confirm(ConfirmationRequest(session_id=c.session_id,customer_id=customer,order_id=c.order.id,
                turn_id=c.turn_id,proposal_version=proposal.terms.proposal_version,proposal_hash=proposal.proposal_hash))
        row["state"]=c.state
        row["confirmations"]=[x.model_dump(mode="json") for x in c.confirmations]
        evidence.append(row)
        scenario=c.scenario;contacted=tuple(c.contacted);refused=tuple(c.refused_customers);counts=dict(c.contact_counts)
        if refusal:break
    plan=c.plan
    assert original==[o.model_dump(mode="json") for o in scenario.orders]
    return {"mode":"offline_scripted_replay","gemini_requests":0,"scripted_confirmations":True,
        "original_commitments":original,"conversations":evidence,"plan":plan.model_dump(mode="json"),
        "proposal_metrics":evaluate_metrics(scenario,plan.allocations).model_dump(),
        "outcome":"ESCALATED" if refusal or any(plan.unfulfilled.values()) or plan.objectives.get("weighted_minimum_shortfall") else "PROPOSAL_READY",
        "original_records_unchanged":True,"authorized_for_execution":False}


def evaluate_replay():
    corpus=json.loads(files("flexsetu").joinpath("fixtures/voice_multilingual.json").read_text())
    bundle=demo_bundle();rows=[]
    for item in corpus["cases"]:
        c=Conversation(bundle.scenario,bundle.questions,"CUSTOMER-A",session_id="corpus-"+item["id"],language=item["language"])
        c.select_question();answer=parse_offline_text(item["utterance"],c);c.submit_answer(answer)
        action="candidate" if c.state=="ANSWER_RECEIVED" else "refuse" if c.state=="REFUSED" else "clarify"
        observed={"action":action}
        if action=="candidate":observed["value"]=c.candidate.value
        expected=item["expected"]
        rows.append({"id":item["id"],"language":item["language"],"expected":expected,"observed":observed,
            "matches_label":all(observed.get(k)==v for k,v in expected.items())})
    return {"evidence_class":"deterministic replay contract agreement, not Gemini extraction accuracy",
        "sample_count":len(rows),"matched":sum(r["matches_label"] for r in rows),"cases":rows,
        "real_model_samples":0,"model_field_accuracy":None,"model_exact_match":None,
        "voice_latency_p50":None,"voice_latency_p95":None}


async def live_smoke(acknowledged=False, input_pcm=None, seconds=30, max_output_bytes=500000):
    """One optional connection and authorized synthetic input; no confirmation."""
    settings=VoiceSettings.from_env()
    if not acknowledged or not settings.provider_enabled():
        raise RuntimeError("Explicit eligible live configuration and processing acknowledgement required.")
    if type(seconds) is not int or not 1<=seconds<=60 or type(max_output_bytes) is not int or not 1<=max_output_bytes<=2_000_000:
        raise ValueError("Invalid bounded smoke limits")
    from flexsetu.voice_provider import create_provider
    bundle=demo_bundle();c=Conversation(bundle.scenario,bundle.questions,"CUSTOMER-A",mode="developer_free")
    c.select_question()
    from flexsetu.voice_protocol import CandidateAnswer
    async def context(payload):
        if payload:raise ValueError("Unexpected context payload")
        return c.context()
    observed=[]
    async def candidate(payload):
        answer=CandidateAnswer.model_validate(payload);c.submit_answer(answer)
        if c.state=="ANSWER_RECEIVED":
            c.prepare_readback();observed.append({"kind":answer.kind,"value":answer.value})
        return {"state":c.state,"readback":c.snapshot()["readback"],"requires_browser_confirmation":True}
    async def readback(payload):
        if payload:raise ValueError("Unexpected readback payload")
        return {"readback":c.snapshot()["readback"],"requires_browser_confirmation":True}
    tools={"get_context":context,"submit_candidate":candidate,"prepare_readback":readback,
        "request_clarification":context,"confirmation_status":context,"recovery_preview":context,"next_question":context}
    data=None
    if input_pcm is not None:
        from pathlib import Path
        path=Path(input_pcm)
        if path.stat().st_size>settings.limits.input_audio_bytes:raise ValueError("PCM input too large")
        data=path.read_bytes()
        if not data or len(data)%2:raise ValueError("Invalid PCM input")
    provider=create_provider(settings.mode,c.context(),tools,model=settings.model,
        api_key=settings.api_key,max_audio_bytes=max(settings.limits.input_audio_bytes,max_output_bytes),timeout_seconds=12)
    kinds={};audio_bytes=0;input_bytes=0;error=None;complete=False;sender=None
    async def upload():
        nonlocal input_bytes
        for i in range(0,len(data),3200):
            chunk=data[i:i+3200]
            await provider.send_audio(chunk,str(c.turn_id));input_bytes+=len(chunk);await asyncio.sleep(.1)
        await provider.audio_end(str(c.turn_id))
    try:
        async with provider:
            if data is None:
                await provider.send_text("This is a synthetic test. Ask only one short selected question in English, then wait. Do not confirm or execute anything.",str(c.turn_id))
            else:sender=asyncio.create_task(upload())
            async with asyncio.timeout(seconds):
                async for event in provider.events():
                    kinds[event.kind]=kinds.get(event.kind,0)+1
                    if event.audio_base64:
                        import base64
                        audio_bytes+=len(base64.b64decode(event.audio_base64))
                        if audio_bytes>max_output_bytes:error="OUTPUT_AUDIO_LIMIT";break
                    if event.kind=="error":error=event.code;break
                    if event.kind=="turn_complete" and event.interaction_complete and audio_bytes:
                        complete=True;break
                    if event.kind=="closed":break
    except TimeoutError:error="SMOKE_TIMEOUT"
    finally:
        if sender:sender.cancel();await asyncio.gather(sender,return_exceptions=True)
    return {"mode":settings.mode,"model":settings.model,"connections":1,"event_counts":kinds,
        "output_audio_bytes":audio_bytes,"input_audio_bytes":input_bytes,
        "observed_candidates":observed,"error_code":error,"transcripts_saved":False,
        "native_output_audio_received":audio_bytes>0,"input_transcription_received":kinds.get("input_transcript",0)>0,
        "microphone_or_asr_verified":False,
        "interaction_completed":complete,"bounded_probe_passed":bool(audio_bytes and complete and not error),
        "authenticated_production_consent":False,"authorized_for_execution":False}
