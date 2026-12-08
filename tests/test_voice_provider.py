"""Actual pinned SDK conformance and controlled transport, never external inference."""
import asyncio
import base64
from types import SimpleNamespace

import pytest

from flexsetu.voice_provider import (
    AdkLiveProvider, INPUT_MIME, OUTPUT_MIME, OfflineProvider, ProviderFailure,
    create_provider, error_code,
)


def run(coroutine):
    return asyncio.run(coroutine)


def live(**kwargs):
    return create_provider("developer_free",{"customer_id":"CUSTOMER-A","turn_id":1},
        kwargs.pop("tools",{}),model="gemini-3.8-live",api_key="synthetic-not-a-key",**kwargs)


def test_offline_never_imports_or_constructs_sdk(monkeypatch):
    import builtins
    original=builtins.__import__
    def guard(name,*args,**kwargs):
        if name.startswith("google"): pytest.fail("Offline must not import Google SDK")
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,"__import__",guard)
    async def check():
        async with create_provider("offline",{}, {},api_key="unused") as p:
            await p.send_text("Synthetic text", "1")
            a=await anext(p.events())
            assert "Offline" in a.text and "Gemini request" in a.text
            assert not hasattr(p,"_client")
    run(check())


@pytest.mark.parametrize("mode",["paid","sponsored_enterprise","", "typo"])
def test_unsupported_modes_fail_closed(mode):
    with pytest.raises(ProviderFailure,match="MODE_NOT_ALLOWED"):
        create_provider(mode,{}, {})


def test_live_requires_exact_model_and_explicit_key():
    for model,key in [("paid-model","synthetic"),("gemini-3.8-live",None)]:
        with pytest.raises(ProviderFailure):
            create_provider("developer_free",{}, {},model=model,api_key=key)
    with pytest.raises(ProviderFailure,match="TOOL_NOT_ALLOWED"):
        live(tools={"reserve_inventory":lambda _: {}})


def test_actual_sdk_start_tool_schema_config_and_cleanup(monkeypatch):
    from google.adk.runners import Runner
    observed={}
    async def fake(self,**kwargs):
        observed.update(kwargs)
        await asyncio.Event().wait()
        if False: yield
    monkeypatch.setattr(Runner,"run_live",fake)
    async def check():
        p=live(tools={"submit_candidate":lambda payload:{"candidate":payload}})
        await p.start()
        await asyncio.sleep(0)
        tool=p._runner.agent.tools[0]
        declaration=tool._get_declaration()
        assert declaration.name=="submit_candidate"
        assert declaration.parameters_json_schema["required"]==["turn_id","payload"]
        assert "minimum_due_at" in declaration.description
        assert p._client.vertexai is False
        config=observed["run_config"]
        assert config.streaming_mode.value=="bidi"
        assert config.save_live_blob is False
        assert config.session_resumption is None
        assert config.telemetry.capture_message_content.value=="NO_CONTENT"
        from google.adk.events import Event
        from google.genai import types
        session=await p._session_service.get_session(app_name="flexsetu_voice",user_id=p._user_id,session_id=p._session_id)
        private=Event(author="user",content=types.Content(role="user",parts=[types.Part(text="synthetic-transcript-not-retained")]),
            input_transcription=types.Transcription(text="synthetic-transcript-not-retained"))
        await p._session_service.append_event(session,private)
        stored=await p._session_service.get_session(app_name="flexsetu_voice",user_id=p._user_id,session_id=p._session_id)
        assert "synthetic-transcript-not-retained" not in str(stored.events)
        await p.send_text("Synthetic response", "1")
        queued=await p._request_queue.get()
        assert queued.content.parts[0].text.startswith("Current transport turn_id: 1")
        await p.send_audio(b"\0\0"*32,"2")
        metadata=await p._request_queue.get()
        assert metadata.partial
        chunk=await p._request_queue.get()
        assert chunk.blob.mime_type==INPUT_MIME and chunk.blob.data==b"\0\0"*32
        await p.audio_end("2")
        assert (await p._request_queue.get()).audio_stream_end
        session_service=p._session_service
        await p.close()
        assert session_service.sessions=={} and p._client is None
    run(check())


def test_tools_are_idempotent_scoped_and_cancellation_safe():
    calls=[]
    async def check():
        p=live(tools={"submit_candidate":lambda value:calls.append(value) or {"ok":True}})
        p._turn_input("1")
        assert await p.dispatch_tool("submit_candidate",{"value":17},"1","call-1")=={"ok":True}
        assert await p.dispatch_tool("submit_candidate",{"value":17},"1","call-1")=={"ok":True}
        assert len(calls)==1
        assert (await p.dispatch_tool("submit_candidate",{"value":18},"1","call-1"))["error"]=="DUPLICATE_TOOL_CONTENT_MISMATCH"
        assert (await p.dispatch_tool("approve",{},"1","call-2"))["error"]=="TOOL_NOT_ALLOWED"
        await p.interrupt("1")
        assert (await p.dispatch_tool("submit_candidate",{"value":20},"1","call-3"))["error"]=="STALE_OR_CANCELLED_TURN"
        assert len(calls)==1
        await p.close()
    run(check())


def test_tool_limit_invalid_payload_and_sanitized_failures():
    def fail(_): raise RuntimeError("synthetic-secret-must-not-leak")
    async def check():
        p=live(tools={"get_context":fail},max_tool_calls=1)
        p._turn_input("1")
        response=await p.dispatch_tool("get_context",{},"1","one")
        assert response=={"error":"PROVIDER_REJECTED"}
        assert (await p.dispatch_tool("get_context",{},"1","two"))["error"]=="TOOL_CALL_LIMIT"
        assert "synthetic-secret" not in str(response)
        await p.close()
        p=live(tools={"get_context":lambda _: {}})
        p._turn_input("1")
        assert (await p.dispatch_tool("get_context",{"x":float("nan")},"1","one"))["error"]=="INVALID_TOOL_PAYLOAD"
        await p.close()
    run(check())


def test_actual_sdk_event_normalization_and_partial_tool_rejection():
    from google.adk.events import Event
    from google.genai import types
    p=live();p._turn_input("1")
    event=Event(author="flexsetu_voice",content=types.Content(role="model",parts=[
        types.Part(inline_data=types.Blob(data=b"\0\0"*40,mime_type=OUTPUT_MIME)),
        types.Part(function_call=types.FunctionCall(id="one",name="get_context",args={"turn_id":"1","payload":{}}))]),
        input_transcription=types.Transcription(text="Twenty"),output_transcription=types.Transcription(text="Read back"),
        turn_complete=True)
    events=p.normalize_event(event)
    assert {e.kind for e in events}=={"audio","tool_call","input_transcript","output_transcript","turn_complete"}
    assert base64.b64decode(next(e.audio_base64 for e in events if e.kind=="audio"))==b"\0\0"*40
    assert not any(e.kind=="tool_call" for e in p.normalize_event(event.model_copy(update={"partial":True})))


def test_sdk_partial_call_cannot_execute_tool():
    from google.adk.events import Event
    from google.genai import types
    calls=[]
    async def check():
        p=live(tools={"get_context":lambda _:calls.append(1) or {}});p._turn_input("1")
        event=Event(author="flexsetu_voice",partial=True,content=types.Content(role="model",parts=[
            types.Part(function_call=types.FunctionCall(id="partial",name="get_context",args={}))]))
        p.normalize_event(event)
        assert (await p.dispatch_tool("get_context",{},"1","partial",require_complete=True))["error"]=="INCOMPLETE_TOOL_CALL"
        assert not calls
        p.normalize_event(event.model_copy(update={"partial":False}))
        assert await p.dispatch_tool("get_context",{},"1","partial",require_complete=True)=={}
        assert calls==[1]
        await p.close()
    run(check())


def test_unknown_sdk_tool_calls_cannot_bypass_call_budget():
    from google.adk.events import Event
    from google.genai import types
    p=live(max_tool_calls=1);p._turn_input("1")
    def call(id):
        return Event(author="flexsetu_voice",content=types.Content(role="model",parts=[
            types.Part(function_call=types.FunctionCall(id=id,name="forbidden_operation",args={}))]))
    p.normalize_event(call("one"))
    p.normalize_event(call("one"))
    with pytest.raises(ProviderFailure,match="TOOL_CALL_LIMIT"):
        p.normalize_event(call("two"))


@pytest.mark.parametrize("status",[None,"IN_PROGRESS","REQUIRES_ACTION","INTERACTION_STATUS_UNSPECIFIED","IDLE"])
def test_actual_sdk_completion_status_is_preserved_without_inventing_terminal(status):
    from google.adk.events import Event
    from google.genai import types
    p=live();p._turn_input("1")
    event=Event(author="flexsetu_voice",turn_complete=True,
        interaction_status=types.InteractionStatus(status) if status else None)
    normalized=p.normalize_event(event)
    assert len(normalized)==1 and normalized[0].kind=="turn_complete"
    assert normalized[0].interaction_status==status
    assert normalized[0].interaction_complete is (status in (None,"IDLE"))


def test_live_idle_after_explicit_sdk_completion_waits_for_next_input():
    async def check():
        p=live(timeout_seconds=.01)
        p._idle_after_completion=True
        reader=asyncio.create_task(anext(p.events()))
        await asyncio.sleep(.03)
        assert not reader.done()
        await p.close()
        assert (await reader).kind=="closed"
    run(check())


def test_output_watchdog_accounts_for_received_audio_playout(monkeypatch):
    from google.adk.events import Event
    from google.genai import types
    p=live()
    monkeypatch.setattr("flexsetu.voice_provider.monotonic",lambda:100.0)
    p._output_playout_deadline=100.0
    event=Event(author="flexsetu_voice",content=types.Content(role="model",parts=[
        types.Part(inline_data=types.Blob(data=b"\0"*48000,mime_type=OUTPUT_MIME))]))
    assert not any(e.kind=="turn_complete" for e in p.normalize_event(event))
    assert p._output_playout_deadline==101.0
    p.normalize_event(event)
    assert p._output_playout_deadline==102.0
    p.normalize_event(Event(author="flexsetu_voice",interrupted=True))
    assert p._output_playout_deadline==100.0


def test_partial_sdk_fragment_cannot_complete_an_interaction():
    from google.adk.events import Event
    p=live()
    events=p.normalize_event(Event(author="flexsetu_voice",partial=True,turn_complete=True))
    assert not any(e.kind=="turn_complete" for e in events)
    assert not p._idle_after_completion


def test_actual_sdk_goaway_usage_and_resumption_handle_not_exposed():
    from google.adk.events import Event
    from google.genai import types
    p=live();p._turn_input("1")
    event=Event(author="flexsetu_voice",go_away=types.LiveServerGoAway(time_left="1s"),
        live_session_resumption_update=types.LiveServerSessionResumptionUpdate(new_handle="never-disclose"),
        usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=7))
    events=p.normalize_event(event)
    assert {e.kind for e in events}=={"goaway","usage"}
    assert "never-disclose" not in str(events)


def test_actual_function_tool_invokes_typed_candidate_without_rounding(monkeypatch):
    from google.adk.runners import Runner
    from flexsetu.demo import demo_bundle
    from flexsetu.voice_protocol import Conversation
    async def fake(*args,**kwargs):
        await asyncio.Event().wait()
        if False:yield
    monkeypatch.setattr(Runner,"run_live",fake)
    async def check():
        bundle=demo_bundle();c=Conversation(bundle.scenario,bundle.questions,"CUSTOMER-A");c.select_question()
        p=live(tools={"submit_candidate":lambda payload:{"value":payload["value"]}})
        async with p:
            p._turn_input("1");p._completed_tool_calls.add("one")
            tool=p._runner.agent.tools[0]
            schema=tool._get_declaration().parameters_json_schema
            assert "CandidateAnswer" in schema["$defs"]
            assert "customer_id" in schema["$defs"]["CandidateAnswer"]["required"]
            candidate=dict(session_id=c.session_id,customer_id=c.customer_id,order_id=c.order.id,
                question_id=c.question.id,turn_id=c.turn_id,kind="minimum",value=17)
            result=await tool.run_async(args={"turn_id":"1","payload":candidate},
                tool_context=SimpleNamespace(function_call_id="one"))
            assert result=={"value":17}
    run(check())


def test_actual_model_connection_attempt_limit(monkeypatch):
    from google.adk.models import Gemini
    from google.adk.runners import Runner
    from contextlib import asynccontextmanager
    async def fake(*args,**kwargs):
        await asyncio.Event().wait()
        if False:yield
    @asynccontextmanager
    async def fake_connect(*args):
        yield object()
    monkeypatch.setattr(Runner,"run_live",fake)
    monkeypatch.setattr(Gemini,"connect",fake_connect)
    async def check():
        async with live() as p:
            model=p._runner.agent.model
            async with model.connect(None):pass
            assert p.connection_attempts==1
            with pytest.raises(ProviderFailure,match="RECONNECT_REQUIRES_NEW_SESSION"):
                async with model.connect(None):pass
    run(check())


def test_request_queue_is_bounded_and_sdk_failures_are_sanitized(monkeypatch):
    from google.adk.runners import Runner
    async def fake(self,**kwargs):
        await asyncio.sleep(.01)
        raise RuntimeError("synthetic-sensitive-provider-payload")
        if False: yield
    monkeypatch.setattr(Runner,"run_live",fake)
    async def check():
        async with live(max_queue=2) as p:
            await p.send_text("one","1");await p.send_text("two","2")
            with pytest.raises(ProviderFailure,match="INPUT_QUEUE_LIMIT"):
                await p.send_text("three","3")
            events=[e async for e in p.events()]
            assert next(e for e in events if e.kind=="error").code=="PROVIDER_REJECTED"
            assert "sensitive" not in str(events)
    run(check())


@pytest.mark.parametrize("data",[b"",b"a",b"\0"*16386,"not-bytes"])
def test_invalid_pcm_frames_rejected(data):
    async def check():
        async with OfflineProvider() as p:
            with pytest.raises(ProviderFailure,match="INVALID_PCM_FRAME"):
                await p.send_audio(data,"1")
    run(check())


def test_audio_budget_queue_budget_and_timeout():
    async def check():
        async with OfflineProvider(max_queue=2,max_audio_bytes=4,timeout_seconds=.01) as p:
            await p.send_audio(b"\0"*4,"1")
            with pytest.raises(ProviderFailure,match="INPUT_AUDIO_LIMIT"):
                await p.send_audio(b"\0\0","1")
            event=await anext(p.events())
            assert event.code=="PROVIDER_TIMEOUT"
            await p.send_text("one","2")
            with pytest.raises(ProviderFailure,match="OUTPUT_QUEUE_LIMIT"):
                await p.send_text("two","3")
    run(check())


@pytest.mark.parametrize("code,expected",[(429,"QUOTA_EXHAUSTED"),(503,"PROVIDER_UNAVAILABLE"),(401,"CREDENTIALS_REJECTED"),(403,"CREDENTIALS_REJECTED")])
def test_failure_classification(code,expected):
    class Failure(Exception): pass
    exc=Failure("private");exc.code=code
    assert error_code(exc)==expected
