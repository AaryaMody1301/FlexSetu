"""Voice CLI experiments are explicit about evidence and never touch a database."""
import json

import pytest

from flexsetu.__main__ import main
from flexsetu.config import VoiceSettings


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.setattr("flexsetu.database.Database.connect",lambda _:pytest.fail("Voice replay must not access PostgreSQL"))


def test_actual_optimizer_demo_through_readback_confirmation(capsys):
    assert main(["voice-demo"])==0
    result=json.loads(capsys.readouterr().out)
    assert result["mode"]=="offline_scripted_replay" and result["gemini_requests"]==0
    assert result["outcome"]=="PROPOSAL_READY"
    assert result["plan"]["validation"]["valid"] and not result["plan"]["authorized_for_execution"]
    today={k:sum(a["quantity"] for a in result["plan"]["allocations"] if a["order_id"]==k and a["arrival_bucket"]==0) for k in "ABC"}
    assert today=={"A":20,"B":10,"C":30}
    assert result["proposal_metrics"]["original_on_time_unit_fill"]==0.6
    assert result["proposal_metrics"]["customer_minima_satisfied"]==3
    assert all(c["readback"] and len(c["confirmations"])==1 for c in result["conversations"])


def test_refusal_has_no_fabricated_confirmation(capsys):
    assert main(["voice-demo","--refusal"])==0
    result=json.loads(capsys.readouterr().out)
    assert result["outcome"]=="ESCALATED"
    assert result["conversations"][0]["confirmations"]==[]
    assert not result["plan"]["scenario"]["hypothetical"]


def test_status_does_not_echo_or_enable_keys(monkeypatch,capsys):
    monkeypatch.setenv("GEMINI_API_KEY","synthetic-not-a-real-key")
    assert main(["voice-status"])==0
    output=capsys.readouterr().out
    assert "synthetic-not-a-real-key" not in output
    assert json.loads(output)["live_enabled"] is False


def test_live_command_requires_explicit_eligible_configuration(capsys):
    assert main(["voice-live-smoke"])==2
    captured=capsys.readouterr()
    assert not captured.out and "Traceback" not in captured.err


def test_replay_evaluation_is_not_model_accuracy(capsys):
    assert main(["voice-evaluate"])==0
    result=json.loads(capsys.readouterr().out)
    assert result["sample_count"]==36
    assert result["real_model_samples"]==0 and result["model_exact_match"] is None


def test_key_hidden_from_settings_repr():
    assert "synthetic-secret" not in repr(VoiceSettings(mode="developer_free",api_key="synthetic-secret"))


def test_optional_pcm_smoke_uses_actual_adapter_interface_without_network(monkeypatch,tmp_path):
    import asyncio
    import base64
    from flexsetu.voice_cli import live_smoke
    from flexsetu.voice_provider import OfflineProvider, ProviderEvent
    class Replay(OfflineProvider):
        async def events(self):
            while not self.input_audio_bytes:await asyncio.sleep(.001)
            yield ProviderEvent(kind="input_transcript",turn_id="1",text="synthetic")
            yield ProviderEvent(kind="audio",turn_id="1",audio_base64=base64.b64encode(bytes(640)).decode())
            yield ProviderEvent(kind="turn_complete",turn_id="1",interaction_complete=True)
    monkeypatch.setenv("FLEXSETU_LIVE_ENABLED","true")
    monkeypatch.setattr(VoiceSettings,"from_env",lambda:VoiceSettings(mode="developer_free",model="gemini-3.8-live",api_key="synthetic-not-a-key"))
    monkeypatch.setattr("flexsetu.voice_provider.create_provider",lambda *a,**k:Replay())
    path=tmp_path/"synthetic.pcm";path.write_bytes(bytes(3200))
    result=asyncio.run(live_smoke(True,path,seconds=1))
    assert result["bounded_probe_passed"] and result["input_audio_bytes"]==3200
    assert result["output_audio_bytes"]==640 and result["input_transcription_received"]
    assert not result["authorized_for_execution"]
