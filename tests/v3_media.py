"""Synthetic transcript -> actual worker turn -> local Piper -> disposable LiveKit subscriber.
Session handle callbacks are driven here, not by a browser. No production settings."""
import asyncio
import json
import os
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock, PropertyMock, patch
from uuid import uuid4

import httpx
from livekit import rtc, api
from general_answers import CONCEPTS
from local_speech import LocalSpeech, load_voice, model_directory
from worker import Receptionist, StopResponse

assert "GROQ_API_KEY" not in os.environ and os.environ["SERVICE_TOKEN"]=="synthetic-test-only"


async def test(lang, question, expected, speech, client):
    created = await client.post("http://api:8000/api/calls", json={"language":lang})
    created.raise_for_status()
    cid = created.json()["call"]
    sender, receiver = rtc.Room(), rtc.Room()
    def token(identity):
        return api.AccessToken("devkey","secret").with_identity(identity).with_grants(
            api.VideoGrants(room_join=True,room=cid)).to_jwt()
    subscribed = asyncio.get_running_loop().create_future()
    @receiver.on("track_subscribed")
    def got(track, *args):
        if not subscribed.done():
            subscribed.set_result(track)
    try:
        await receiver.connect("ws://media:7880",token("synthetic-patient"))
        await sender.connect("ws://media:7880",token("worker"))
        source=rtc.AudioSource(48000,1)
        local=rtc.LocalAudioTrack.create_audio_track("reception",source)
        await sender.local_participant.publish_track(local)
        remote = await asyncio.wait_for(subscribed,8)
        stream=rtc.AudioStream(remote,sample_rate=48000,num_channels=1)
        async def listen():
            async for ev in stream:
                if any(abs(x)>100 for x in ev.frame.data):
                    return time.perf_counter()
        agent=Receptionist(NS(name=cid, remote_participants={}),lang,Mock())
        agent.recognizer=Mock()
        await agent.claim(client)
        assert agent.epoch
        session=Mock(user_state="listening")
        session.say.side_effect=lambda *a,**k:Mock(interrupted=False)
        speech.update_options(target_language_code=lang)
        with patch.object(Receptionist,"session",new_callable=PropertyMock,return_value=session):
            at=time.perf_counter()
            try:
                await agent.on_user_turn_completed(None,NS(text_content=question))
            except StopResponse:
                pass
            returned=time.perf_counter()
            reply=session.say.call_args.args[0] if session.say.called else ""
            if reply!=expected:
                raise AssertionError("No locally validated answer returned for "+lang)
            frames=[]
            async with speech.synthesize(reply) as audio:
                async for event in audio:
                    frames.append(event.frame)
            audio=rtc.combine_audio_frames(frames)
            sampler=rtc.AudioResampler(audio.sample_rate,48000,num_channels=1)
            blocks=sampler.push(audio)+sampler.flush()
            pcm=b"".join(bytes(block.data) for block in blocks)
            assert len(pcm)>48000
            ready=time.perf_counter()
            session.current_speech=agent.last_reply
            agent.playback_state(NS(new_state="speaking"))
            listener=asyncio.create_task(listen())
            for pos in range(0,len(pcm),960):
                data=pcm[pos:pos+960].ljust(960,b"\x00")
                await source.capture_frame(rtc.AudioFrame(data,48000,1,480))
            await source.wait_for_playout()
            first=await asyncio.wait_for(listener,3)
            agent.played(agent.last_reply)
            if agent.receipts:
                await asyncio.gather(*tuple(agent.receipts))
            print(json.dumps(dict(worker=sys.argv[1],language=lang,turn=agent.reply_turn,
                phase=agent.playback[agent.reply_turn],api_worker_ms=round(1000*(returned-at)),
                tts_buffer_ms=round(1000*(ready-returned)),first_remote_ms=round(1000*(first-at)),
                transport_ms=round(1000*(first-ready)),samples=len(pcm)//2)),flush=True)
        await stream.aclose()
        await source.aclose()
    finally:
        await sender.disconnect()
        await receiver.disconnect()


async def run():
    root=model_directory()
    speech=LocalSpeech("en-IN",{lang:load_voice(root/(name+".onnx")) for lang,name in
                [("en","en_US-lessac-medium"),("hi","hi_IN-pratham-medium")]})
    async with httpx.AsyncClient(timeout=15,trust_env=False) as client:
        if os.getenv("V3_PUBLIC_MEDIA")=="1":
            # Same subscriber assertions and real worker as the definition
            # suite. The content check stays independent of the source module.
            examples = [
                [("en-IN", "Where is the canteen?", "You'll find the canteen on the ground floor of Block C."),
                 ("hi-IN", "लिफ्ट कहाँ है?", "हर ब्लॉक की मुख्य लॉबी के पास लिफ्ट है।")],
                [("en-IN", "When does the pharmacy close?", "The pharmacy opens at 8 a.m. and closes at 10 p.m."),
                 ("hi-IN", "canteen kahan hai?", "ब्लॉक सी के भूतल पर कैंटीन है।")]]
            for lang,q,expected in examples[int(sys.argv[1])]:
                await asyncio.wait_for(test(lang,q,expected,speech,client),45)
            return
        for (concept,lang),(q,expected) in CONCEPTS.items():
            if concept==("eclipse","triangle")[int(sys.argv[1])]:
                await asyncio.wait_for(test(lang,q,expected,speech,client),45)


asyncio.run(run())
