"""Fast provider PCM bursts must be paced before bounded browser playback."""
import base64
import time

from fastapi.testclient import TestClient

from flexsetu.main import create_app
from flexsetu.voice_provider import OfflineProvider, ProviderEvent


def test_provider_audio_is_not_dumped_as_an_unbounded_playback_burst(monkeypatch):
    class Burst(OfflineProvider):
        async def __aenter__(self):
            chunk=base64.b64encode(bytes(16384)).decode()
            for _ in range(3):self._put(ProviderEvent(kind="audio",turn_id="1",audio_base64=chunk))
            self._put(ProviderEvent(kind="closed",turn_id="1"))
            return self
    monkeypatch.setenv("FLEXSETU_MODE","offline")
    monkeypatch.setattr("flexsetu.voice_provider.create_provider",lambda *a,**k:Burst())
    headers={"origin":"http://127.0.0.1","host":"127.0.0.1"}
    with TestClient(create_app(),base_url="http://127.0.0.1") as client:
        session=client.post("/v1/voice/sessions",headers=headers,json={"customer_id":"CUSTOMER-A"}).json()
        with client.websocket_connect("ws://127.0.0.1/v1/voice/sessions/"+session["session_id"]+"/stream",headers=headers) as ws:
            ws.send_json({"type":"authenticate","token":session["token"]})
            assert ws.receive_json()["type"]=="ready"
            started=time.monotonic();received=0
            while received<3:
                event=ws.receive_json()
                if event.get("event",{}).get("kind")=="audio":received+=1
            assert time.monotonic()-started>=0.4
