"""Local, session-scoped voice transport. No business mutation or consent API."""
import asyncio
import base64
from collections import deque
from dataclasses import dataclass, field
from hmac import compare_digest
from importlib.resources import files
import json
import secrets
from threading import RLock
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import Field, TypeAdapter

from flexsetu.config import VoiceSettings
from flexsetu.demo import demo_bundle
from flexsetu.importing import _no_duplicate_keys
from flexsetu.planning import Contract
from flexsetu.planning_api import bounded
from flexsetu.schemas import Identifier


class StartSession(Contract):
    incident_id: Literal["shortage_001"]="shortage_001"
    customer_id: Literal["CUSTOMER-A","CUSTOMER-B","CUSTOMER-C"]
    language: Literal["en","hi","gu","mr","hinglish","gu-en"]="en"
    external_audio_ack: bool=Field(default=False,strict=True)
    previous_session_id: str | None=Field(default=None,max_length=128)
    previous_token: str | None=Field(default=None,max_length=128)


class Auth(Contract):
    type: Literal["authenticate"]
    token: str=Field(min_length=32,max_length=128)


class TextMessage(Contract):
    type: Literal["text"]
    text: str=Field(min_length=1,max_length=2000)
    turn_id: str=Field(min_length=1,max_length=128)


class AudioMessage(Contract):
    type: Literal["audio"]
    data: str=Field(min_length=1,max_length=9000)
    turn_id: str=Field(min_length=1,max_length=128)


class TurnMessage(Contract):
    type: Literal["audio_end","interrupt","reject"]
    turn_id: str=Field(min_length=1,max_length=128)


class ReadbackMessage(Contract):
    type: Literal["readback_ack"]
    proposal_hash: str=Field(pattern=r"^[0-9a-f]{64}$")
    turn_id: str=Field(min_length=1,max_length=128)


class ConfirmMessage(Contract):
    type: Literal["confirm"]
    proposal_hash: str=Field(pattern=r"^[0-9a-f]{64}$")
    proposal_version: int=Field(strict=True,ge=1,le=100)
    turn_id: str=Field(min_length=1,max_length=128)


class EndMessage(Contract):
    type: Literal["end"]


Incoming=TypeAdapter(Annotated[TextMessage|AudioMessage|TurnMessage|ReadbackMessage|ConfirmMessage|EndMessage,
    Field(discriminator="type")])


@dataclass
class SessionRecord:
    conversation: object
    token: str=field(repr=False)
    created: float
    touched: float
    connected: bool=False
    closed: bool=False
    consumed: bool=False
    input_bytes: int=0
    output_bytes: int=0
    turns: int=0
    audio_active: bool=False
    tools: int=0
    usage: dict=field(default_factory=dict)
    closed_at: float | None=None
    provider: object=field(default=None,repr=False)
    frames: deque=field(default_factory=deque)
    lock: RLock=field(default_factory=RLock,repr=False)


class SessionStore:
    """Process-local bounded state/counters, not a persistent daily spending cap."""
    def __init__(self,settings:VoiceSettings):
        self.settings=settings; self.records={}; self.lock=RLock()
        self.started=0; self.live_started=0; self.errors=0
        self.disabled=False

    def live_enabled(self):
        return not self.disabled and self.settings.provider_enabled()

    def prune(self):
        now=monotonic()
        for key,record in list(self.records.items()):
            if now-record.created>self.settings.limits.session_seconds:
                if not record.connected: self.records.pop(key)

    def get(self,session_id,token):
        with self.lock:
            self.prune(); record=self.records.get(session_id)
            if record is None or not isinstance(token,str) or not token.isascii() or not compare_digest(record.token,token):
                raise ValueError("Invalid session credentials.")
            if monotonic()-record.created>self.settings.limits.session_seconds:
                raise ValueError("Session expired.")
            return record

    def create(self,request:StartSession):
        from flexsetu.voice_protocol import Conversation
        with self.lock:
            self.prune(); limit=self.settings.limits
            if self.started>=limit.session_starts or sum(not r.closed or r.provider is not None for r in self.records.values())>=limit.sessions:
                raise HTTPException(429,"Local session limit reached; close an existing session.")
            if self.settings.live and (not request.external_audio_ack or not self.live_enabled()):
                raise HTTPException(403,"Explicit external processing acknowledgement and live enablement are required.")
            if self.settings.live and self.live_started>=limit.live_starts:
                raise HTTPException(429,"Process-local live start limit reached.")
            bundle=demo_bundle(); scenario=bounded(bundle.scenario,0.25); kwargs={}
            if request.previous_session_id or request.previous_token:
                previous=self.get(request.previous_session_id,request.previous_token)
                if previous.connected or not previous.closed or previous.consumed:
                    raise ValueError("Previous session must be closed and unused for continuation.")
                old=previous.conversation
                scenario=old.scenario
                kwargs=dict(contacted=tuple(old.contacted),refused_customers=tuple(old.refused_customers),
                    contact_counts=dict(old.contact_counts))
            sid="voice-"+secrets.token_urlsafe(24)
            conversation=Conversation(scenario,bundle.questions,customer_id=request.customer_id,
                session_id=sid,incident_id=request.incident_id,language=request.language,mode=self.settings.mode,
                contact_budget=limit.contacts,max_per_customer=limit.questions_per_customer,
                ttl_seconds=limit.session_seconds,**kwargs)
            conversation.select_question()
            if request.previous_session_id:previous.consumed=True
            now=monotonic(); record=SessionRecord(conversation,secrets.token_urlsafe(32),now,now)
            self.records[sid]=record; self.started+=1; self.live_started+=int(self.settings.live)
            return sid,record


def _origin_allowed(scope,origin):
    """Same-origin loopback only; never trust an arbitrary Host as an origin grant."""
    if not origin:return False
    try:
        o=urlsplit(origin)
        headers=dict(scope.get("headers",()))
        host=headers.get(b"host",b"").decode("ascii")
        h=urlsplit("http://"+host)
        return (o.scheme in {"http","https"} and o.hostname in {"127.0.0.1","localhost","::1"}
            and h.hostname==o.hostname and (h.port or 80)==(o.port or (443 if o.scheme=="https" else 80))
            and not o.username and not o.password and not o.query and not o.fragment and o.path in {"","/"})
    except (ValueError,UnicodeError):return False


def _view(record):
    value=jsonable_encoder(record.conversation.snapshot())
    value["turn_id"]=str(value["turn_id"])
    order=record.conversation.order
    value["original_order"]={"id":order.id,"quantity":order.quantity,"sku":order.sku,
        "warehouse":order.warehouse,"original_due_at":order.original_due_at.isoformat()}
    value["usage"]={"input_audio_bytes":record.input_bytes,"output_audio_bytes":record.output_bytes,
        "turns":record.turns,"validated_tool_calls":record.tools,"provider":record.usage,
        "elapsed_seconds":(record.closed_at or monotonic())-record.created}
    return value


def router():
    r=APIRouter()

    @r.get("/voice",include_in_schema=False)
    def interface():
        return Response(files("flexsetu").joinpath("voice_web/index.html").read_bytes(),media_type="text/html",
            headers={"Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'",
                "Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    @r.get("/voice/assets/{name}",include_in_schema=False)
    def asset(name:str):
        allowed={"voice.js":"text/javascript","audio.js":"text/javascript","pcm-worklet.js":"text/javascript","voice.css":"text/css"}
        if name not in allowed:raise HTTPException(404,"Asset not found.")
        return Response(files("flexsetu").joinpath("voice_web",name).read_bytes(),media_type=allowed[name],
            headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    @r.get("/v1/voice/capabilities")
    def capabilities(request:Request):
        settings=request.app.state.voice_store.settings
        return {"mode":settings.mode,"live_enabled":request.app.state.voice_store.live_enabled(),"model":settings.model,
            "offline_replay":True,"audio_input":"pcm_s16le;rate=16000;channels=1",
            "audio_output":"pcm_s16le;rate=24000;channels=1","browser_confirmation_required":True,
            "production_consent":False,"authorized_for_execution":False,
            "limits":vars(settings.limits),"counter_scope":"process lifetime; resets on restart",
            "counters":{"session_starts":request.app.state.voice_store.started,
                "live_starts":request.app.state.voice_store.live_started,"errors":request.app.state.voice_store.errors}}

    @r.post("/v1/voice/sessions")
    def start(body:StartSession,request:Request):
        if not _origin_allowed(request.scope,request.headers.get("origin")):
            raise HTTPException(403,"Same-origin local browser required.")
        try:sid,record=request.app.state.voice_store.create(body)
        except (ValueError,RuntimeError):raise HTTPException(422,"Session cannot be created for this scope.") from None
        return {"session_id":sid,"token":record.token,"view":_view(record)}

    @r.post("/v1/voice/provider/disable")
    async def disable(request:Request):
        if not _origin_allowed(request.scope,request.headers.get("origin")):
            raise HTTPException(403,"Same-origin local browser required.")
        store=request.app.state.voice_store
        with store.lock:
            store.disabled=True
            providers=[x.provider for x in store.records.values() if x.provider is not None]
        await asyncio.gather(*(p.close() for p in providers),return_exceptions=True)
        return {"live_enabled":False,"restart_required_to_enable":True}

    @r.websocket("/v1/voice/sessions/{session_id}/stream")
    async def stream(ws:WebSocket,session_id:str):
        from flexsetu.voice_provider import create_provider
        from flexsetu.voice_protocol import CandidateAnswer,ConfirmationRequest,parse_offline_text
        if not _origin_allowed(ws.scope,ws.headers.get("origin")):
            await ws.close(code=1008);return
        await ws.accept()
        store=ws.app.state.voice_store; settings=store.settings; limits=settings.limits
        record=None; provider=None; sender=None; attached=False; send_lock=asyncio.Lock()
        async def send(value):
            async with send_lock:
                await asyncio.wait_for(ws.send_json(jsonable_encoder(value)),timeout=3)
        async def receive(timeout):
            packet=await asyncio.wait_for(ws.receive(),timeout=timeout)
            if packet["type"]=="websocket.disconnect":raise WebSocketDisconnect()
            raw=packet.get("text")
            if raw is None or len(raw.encode())>limits.frame_bytes:raise ValueError("Invalid frame")
            def constant(value):raise ValueError("Invalid JSON")
            return json.loads(raw,object_pairs_hook=_no_duplicate_keys,parse_constant=constant)
        def change(fn,*args,**kwargs):
            with record.lock:return fn(*args,**kwargs)
        def interaction(audio=False):
            with record.lock:
                if not audio or not record.audio_active:
                    if record.turns>=limits.turns:raise ValueError("Turn budget")
                    record.turns+=1
                record.audio_active=audio
        async def state():await send({"type":"state","view":await asyncio.to_thread(change,lambda:_view(record))})
        async def submit(payload):
            def apply():
                c=record.conversation
                candidate=CandidateAnswer.model_validate(payload)
                c.submit_answer(candidate)
                if c.state=="ANSWER_RECEIVED":c.prepare_readback()
                return c.snapshot()
            await asyncio.to_thread(change,apply);await state()
            c=record.conversation
            return {"context":c.context(),"readback":_view(record).get("readback"),
                "terms":_view(record).get("terms"),"preview":c.recovery_preview()}
        async def tool(name,payload):
            with record.lock:
                record.tools+=1
                if record.tools>limits.tool_calls:raise ValueError("Tool budget exhausted")
            c=record.conversation
            if name=="submit_candidate":return await submit(payload)
            if payload:raise ValueError("Unexpected tool arguments")
            if name=="get_context":return await asyncio.to_thread(change,c.context)
            if name=="next_question":return {"question":(await asyncio.to_thread(change,c.context)).get("question")}
            if name=="request_clarification":await asyncio.to_thread(change,c.clarify);await state();return {"clarification_required":True}
            if name=="prepare_readback":
                if c.state=="ANSWER_RECEIVED":await asyncio.to_thread(change,c.prepare_readback)
                return {"readback":_view(record).get("readback"),"requires_browser_confirmation":True}
            if name=="confirmation_status":return {"state":str(c.state),"production_consent":False}
            if name=="recovery_preview":return await asyncio.to_thread(change,c.recovery_preview)
            raise ValueError("Tool not allowed")
        async def output():
            audio_deadline=monotonic()
            async for event in provider.events():
                if settings.live and not store.live_enabled():raise ValueError("Provider disabled")
                event=jsonable_encoder(event)
                if event.get("turn_id") and event["turn_id"]!=str(record.conversation.turn_id):continue
                record.touched=monotonic()
                if event.get("kind")=="usage":record.usage.update(event.get("usage") or {})
                if event.get("kind")=="audio":
                    audio=base64.b64decode(event.get("audio_base64", ""),validate=True)
                    record.output_bytes+=len(audio)
                    if len(audio)%2 or record.output_bytes>limits.output_audio_bytes:raise ValueError("Output audio limit")
                    # Native audio may arrive faster than playback. Keep only a
                    # small lead; the provider's bounded queue supplies backpressure.
                    await asyncio.sleep(max(0,audio_deadline-monotonic()-0.2))
                    if settings.live and not store.live_enabled():raise ValueError("Provider disabled")
                    audio_deadline=max(monotonic(),audio_deadline)+len(audio)/48000
                if event.get("kind")=="interrupted":
                    audio_deadline=monotonic()
                    record.audio_active=False
                    await asyncio.to_thread(change,record.conversation.interrupt)
                    event["turn_id"]=str(record.conversation.turn_id)
                    await state()
                if event.get("kind") in {"error","goaway"}:
                    if record.conversation.state not in {"PROPOSAL_READY","ESCALATED","REFUSED","CLOSED"}:
                        await asyncio.to_thread(change,record.conversation.interrupt);await state()
                    event["turn_id"]=str(record.conversation.turn_id)
                    messages={"QUOTA_EXHAUSTED":"Gemini quota exhausted. Use an explicitly offline session or wait within your verified free quota.",
                        "CREDENTIALS_REJECTED":"Gemini credentials were rejected. Check the server configuration; unconfirmed terms were not applied.",
                        "PROVIDER_TIMEOUT":"The provider response timed out safely. Unconfirmed terms were not applied.",
                        "PROVIDER_UNAVAILABLE":"Gemini is temporarily unavailable. Use an explicitly offline session.",
                        "RECONNECT_REQUIRES_NEW_SESSION":"The provider ended this connection. Start a new scoped session; confirmations are not replayed."}
                    event["text"]=messages.get(event.get("code"),"The provider stopped safely. No unconfirmed terms were applied.")
                if event.get("kind")=="turn_complete" and event.get("interaction_complete"):
                    record.audio_active=False
                await send({"type":"provider","event":event})
                if event.get("kind")=="closed":
                    await ws.close(code=1012);return
        try:
            auth=Auth.model_validate(await receive(5))
            with store.lock:
                record=store.get(session_id,auth.token)
                if record.connected or record.closed:raise ValueError("Session unavailable")
                record.connected=True
                attached=True
            c=record.conversation
            if c.question is None:
                await send({"type":"ready","view":_view(record)});return
            names=("get_context","next_question","submit_candidate","request_clarification",
                "prepare_readback","confirmation_status","recovery_preview")
            callbacks={name:(lambda payload,name=name:tool(name,payload)) for name in names}
            provider=create_provider(settings.mode,c.context(),callbacks,model=settings.model,api_key=settings.api_key,
                max_queue=limits.queue_messages,timeout_seconds=15,max_tool_calls=limits.tool_calls,
                max_audio_bytes=limits.output_audio_bytes)
            record.provider=provider
            await provider.__aenter__()
            await send({"type":"ready","view":_view(record)});sender=asyncio.create_task(output())
            if settings.live:
                await provider.send_text("Begin this synthetic session by asking only the selected question in the selected language. Wait for the customer's answer; do not submit an answer or confirmation yourself.",str(c.turn_id))
            while True:
                elapsed=monotonic()-record.created
                if elapsed>=limits.session_seconds:raise ValueError("Session expired")
                if sender.done():
                    sender.result();break
                if settings.live and not store.live_enabled():raise ValueError("Provider disabled")
                try:raw=await receive(min(limits.idle_seconds,limits.session_seconds-elapsed))
                except TimeoutError:
                    if monotonic()-record.created>=limits.session_seconds or monotonic()-record.touched>=limits.idle_seconds:
                        raise
                    continue
                if settings.live and not store.live_enabled():raise ValueError("Provider disabled")
                now=monotonic();record.touched=now
                while record.frames and now-record.frames[0]>1:record.frames.popleft()
                record.frames.append(now)
                if len(record.frames)>60:raise ValueError("Rate limit")
                message=Incoming.validate_python(raw)
                if isinstance(message,EndMessage):break
                if message.turn_id!=str(c.turn_id):
                    if isinstance(message,AudioMessage) or isinstance(message,TurnMessage) and message.type=="audio_end":
                        continue  # Queued cancelled audio cannot change state.
                    raise ValueError("Stale turn")
                if isinstance(message,TextMessage):
                    interaction()
                    await provider.send_text(message.text,message.turn_id)
                    if not settings.live:
                        answer=parse_offline_text(message.text,c)
                        await submit(answer.model_dump())
                elif isinstance(message,AudioMessage):
                    audio=base64.b64decode(message.data,validate=True)
                    record.input_bytes+=len(audio)
                    if not audio or len(audio)%2 or len(audio)>limits.audio_chunk_bytes or record.input_bytes>limits.input_audio_bytes:
                        raise ValueError("Audio limit")
                    interaction(audio=True)
                    await provider.send_audio(audio,message.turn_id)
                elif isinstance(message,ReadbackMessage):
                    await asyncio.to_thread(change,c.acknowledge_readback,message.proposal_hash,int(message.turn_id))
                elif isinstance(message,ConfirmMessage):
                    confirmation=ConfirmationRequest(session_id=session_id,customer_id=c.customer_id,
                        order_id=c.order.id,turn_id=int(message.turn_id),proposal_hash=message.proposal_hash,
                        proposal_version=message.proposal_version)
                    await asyncio.to_thread(change,c.confirm,confirmation,source="browser")
                elif message.type=="interrupt":
                    record.audio_active=False
                    await provider.interrupt(message.turn_id);await asyncio.to_thread(change,c.interrupt)
                elif message.type=="reject":await asyncio.to_thread(change,c.clarify)
                else:
                    record.audio_active=False
                    await provider.audio_end(message.turn_id)
                await state()
        except WebSocketDisconnect:pass
        except (ValueError,RuntimeError,TimeoutError,RecursionError,UnicodeError):
            store.errors+=1
            try:await send({"type":"error","code":"session_stopped","message":"Session stopped safely. Check limits or use a new offline/text session; unconfirmed terms were not applied."})
            except (RuntimeError,TimeoutError):pass
        finally:
            if record and attached:
                with record.lock:
                    record.conversation.close();record.connected=False;record.closed=True;record.closed_at=monotonic()
            if sender:sender.cancel()
            async def release():
                try:
                    if sender:await asyncio.gather(sender,return_exceptions=True)
                    if provider:await provider.close()
                finally:
                    if record and attached:record.provider=None
            # Invalidating unconfirmed terms is synchronous and precedes any
            # cancellable provider cleanup. Cleanup itself survives client abort.
            cleanup=asyncio.create_task(release())
            try:await asyncio.shield(cleanup)
            except asyncio.CancelledError:raise
            try:await send({"type":"closed"});await ws.close()
            except (RuntimeError,WebSocketDisconnect,TimeoutError):pass
    return r
