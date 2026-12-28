"""Synthetic microphone and speaker test through the deployed API, LiveKit worker and Sarvam.

Run only on a disposable stack. TEST_STAFF_PASSWORD enables authenticated staff checks.
"""
import argparse
import asyncio
from array import array
import base64
from contextlib import AsyncExitStack
import io
import json
import math
import os
import re
import wave

import httpx
from livekit import rtc


class Caller:
    line_limit = 95         # seconds to wait in line

    def __init__(self, client, language):
        self.client = client
        self.language = language
        self.room = rtc.Room()
        self.source = rtc.AudioSource(16000, 1)
        self.text = asyncio.Queue()
        self.tasks = set()
        self.closing = False
        self.audio = {}
        self.input_end = self.reply_start = None

    def watch(self, coroutine):
        if self.closing:
            coroutine.close()
            return
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def connect(self, *, device=None):
        params = {"language": self.language}
        if device:
            from uuid import uuid4
            response = await self.client.post("/api/calls", json={**params, "device": device, "request_id":str(uuid4())})
        else:
            response = await self.client.post("/api/calls", params=params)
        response.raise_for_status()
        admission = response.json()
        self.close_secret = admission["close_secret"]
        if admission.get("queued"):
            # Preserve the original close secret so finally: close() can also
            # clean up a test caller whose admission expires.
            self.call = admission["call"]
            async with asyncio.timeout(self.line_limit):
                while not admission.get("token"):
                    await asyncio.sleep(2)
                    result = await self.client.post(f"/api/calls/{self.call}/wait",
                                                    json={"secret": self.close_secret})
                    result.raise_for_status()
                    admission = result.json()
                    if admission.get("ended"):
                        raise AssertionError("Test caller left the queue before admission")
        token = admission["token"]
        payload = token.split(".")[1]
        self.call = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["video"]["room"]

        async def receive_audio(track, participant):
            identity = participant.identity
            stream = rtc.AudioStream(track)
            try:
                async for event in stream:
                    if max(event.frame.data, default=0) > 150:
                        self.audio[identity] = self.audio.get(identity, 0) + 1
                        if (participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT
                                and self.input_end is not None and self.reply_start is None):
                            now = asyncio.get_running_loop().time()
                            if now >= self.input_end:
                                self.reply_start = now
            finally:
                await stream.aclose()

        @self.room.on("track_subscribed")
        def subscribed(track, publication, participant):
            if track.kind == rtc.TrackKind.KIND_AUDIO:
                self.watch(receive_audio(track,participant))

        async def receive_text(reader, sender):
            words = await reader.read_all()
            source = reader.info.attributes.get("lk.transcribed_track_id")
            microphone = self.room.local_participant.track_publications
            if (source in microphone and words and os.getenv("LIVEKIT_API_KEY")=="recovery"
                    and os.getenv("TEST_STAFF_LOGIN")=="trial1" and hasattr(self,"synthetic_captions")):
                self.synthetic_captions.append(words)
            if source not in microphone and words and not sender.startswith("staff-"):
                await self.text.put(words)

        self.room.register_text_stream_handler("lk.transcription",lambda reader,sender:self.watch(receive_text(reader,sender)))
        await self.room.connect(os.environ["LIVEKIT_URL"],token)
        track = rtc.LocalAudioTrack.create_audio_track("synthetic microphone",self.source)
        await self.room.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))

    async def hear(self, expected, private=False, timeout=90):
        collected = ""
        try:
            async with asyncio.timeout(timeout):
                while not re.search(expected,collected,re.I):
                    collected += " " + await self.text.get()
                # A staff microphone or a previous reply cannot satisfy a new spoken turn.
                while not any(self.audio.values()) or (self.input_end is not None and self.reply_start is None):
                    await asyncio.sleep(.05)
        except TimeoutError:
            detail = "Verification turn." if private else "Timed out waiting for matching transcript and audio."
            raise AssertionError(f"Expected {expected!r}. {detail}") from None
        return collected

    async def say(self, phrase, expected, private=False):
        # Generate input independently of the receptionist's streaming TTS.
        response = await self.client.post("https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key":os.environ["SARVAM_API_KEY"]},
            json={"text":phrase,"target_language_code":self.language,"model":"bulbul:v3","speaker":"shubh",
                  "speech_sample_rate":16000,"output_audio_codec":"wav"})
        response.raise_for_status()
        with wave.open(io.BytesIO(base64.b64decode(response.json()["audios"][0]))) as stream:
            assert (stream.getframerate(),stream.getnchannels(),stream.getsampwidth()) == (16000,1,2)
            data = stream.readframes(stream.getnframes())
        while not self.text.empty():
            self.text.get_nowait()
        self.input_end = self.reply_start = None
        self.audio.clear()
        # Exclude REST synthesis and two seconds of trailing silence from the estimate.
        end = 6400 + len(data)
        data = bytes(6400) + data + bytes(64000)
        for offset in range(0,len(data),640):
            frame = data[offset:offset+640].ljust(640,b"\0")
            await self.source.capture_frame(rtc.AudioFrame(frame,16000,1,320))
            if offset < end <= offset + 640:
                self.input_end = (asyncio.get_running_loop().time() + self.source.queued_duration
                                  - (offset + 640 - end) / 32000)
        await self.source.wait_for_playout()
        result = await self.hear(expected,private)
        if not private:
            delay = f"{1000*(self.reply_start-self.input_end):.0f} ms"
            print("PASS spoken turn:", expected, "estimated input end to agent audio:", delay, flush=True)
        return result

    async def close(self):
        if self.closing:
            return
        self.closing = True
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        await self.room.disconnect()
        await self.source.aclose()
        if hasattr(self, "call"):
            response = await self.client.post(f"/api/calls/{self.call}/end", json={"secret":self.close_secret})
            response.raise_for_status()


async def verify_by_voice(caller, auth, reference, scope, request, expected):
    hindi = caller.language == "hi-IN"
    record = os.getenv("TEST_IDENTITY_RECORD", "synthetic-" + reference)
    supervisor = (os.environ["TEST_SUPERVISOR_LOGIN"], os.environ["TEST_SUPERVISOR_PASSWORD"])
    review = await caller.client.post("/api/staff/identities", auth=supervisor,
                                      json={"reference":reference,"identity_record":record})
    review.raise_for_status()
    grant = await caller.client.post("/api/staff/access",auth=auth,json={"reference":reference,"scope":scope,
        "actor":"patient","identity_record":record})
    grant.raise_for_status()
    data = grant.json()
    await caller.say(request,"अलग बोलें" if hindi else "one digit at a time")
    digits = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ" if hindi else
              "zero one two three four five six seven eight nine").split()
    patient, code = (" ".join(digits[int(n)] for n in str(data[key])) for key in ("patient", "code"))
    numbers = (f"मेरा मरीज नंबर है {patient} और मेरा कोड है {code}" if hindi else
               f"My patient number is {patient} and my return code is {code}")
    retry = "सत्यापन नहीं हो पाया" if hindi else "could not verify those details"
    for attempt in range(2):
        reply = await caller.say(numbers, f"(?:{expected}|{retry})", private=True)
        if re.search(expected, reply, re.I):
            print("PASS spoken verification:", scope, flush=True)
            return
        if attempt == 0:
            print("Verification requested a second reading", flush=True)
    raise AssertionError("Spoken verification failed after two readings")


async def journey(language, urgent, resume=False, wait_fallback=False):
    hindi = language == "hi-IN"
    auth = (os.environ["TEST_STAFF_LOGIN"],os.environ["TEST_STAFF_PASSWORD"])
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(httpx.AsyncClient(base_url="http://api:8000",timeout=60))
        caller = Caller(client,language)
        stack.push_async_callback(caller.close)
        await caller.connect()
        await caller.hear("कैसे मदद" if hindi else "help you today")
        print("PASS audible greeting:",language,flush=True)
        async def speak(hi,en,hi_match,en_match):
            return await caller.say(hi if hindi else en,hi_match if hindi else en_match)
        if not urgent:
            registration = await speak("मैं नया मरीज हूँ।","I am a new patient.","अपना नाम बताइए","Please tell me your name")
            await speak("मेरा नाम रीमा है।","Call me Rima.","रेफरल","referral")
            await speak("पहली सलाह।","First consultation.","नहीं कहें","yes or no")
            if resume:
                draft = re.search(r"D-\d+",registration).group()
                await caller.close()
                caller = Caller(client,language)
                stack.push_async_callback(caller.close)
                await caller.connect()
                await caller.hear("कैसे मदद" if hindi else "help you today")
                await verify_by_voice(caller,auth,draft,"intake","मेरा पंजीकरण जारी रखें।" if hindi else
                                      "Resume my intake.","नहीं कहें" if hindi else "yes or no")
            await speak("नहीं।","No thanks.","रद्द करें","or cancel")
            await speak("पुष्टि करें।","Confirm.","मदद","How can I help")
        await speak("अगला अपॉइंटमेंट बुक करें।","Book the next available appointment.","इसे बुक","confirm to book")
        if urgent:
            await speak("मुझे साँस नहीं आ रही है।","I have chest pain and need help.","कॉल पर बने रहें","stay on the call")
            response = await client.get("/api/staff/handoffs",auth=auth)
            response.raise_for_status()
            packet = next(r for r in response.json() if r["call"] == caller.call)
            assert packet["urgency"] == "Urgent" and "Unconfirmed offer" in packet["context"]
            assert packet["state"] == "Waiting for staff" and packet["canAccept"]
            endpoint = "/api/staff/handoffs/"+caller.call+"/accept"
            accepted = await client.post(endpoint, auth=auth)
            accepted.raise_for_status()
            if wait_fallback:
                caller.audio.clear()
                await caller.hear("अभी भी हमारे स्टाफ" if hindi else "request is still open", timeout=110)
                items = await client.get("/api/staff/handoffs",auth=auth)
                assert next(r for r in items.json() if r["call"]==caller.call)["state"] == "Waiting for staff"
                print("PASS audible fallback and open staff request",flush=True)
                accepted = await client.post(endpoint,auth=(os.environ["TEST_SUPERVISOR_LOGIN"],os.environ["TEST_SUPERVISOR_PASSWORD"]))
                accepted.raise_for_status()
            staff = rtc.Room()
            await staff.connect(os.environ["LIVEKIT_URL"],accepted.json()["token"])
            stack.push_async_callback(staff.disconnect)
            source = rtc.AudioSource(16000,1)
            stack.push_async_callback(source.aclose)
            await staff.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("staff microphone",source),
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            tone = array("h",(int(4000*math.sin(2*math.pi*440*i/16000)) for i in range(320))).tobytes()
            async with asyncio.timeout(15):
                while not caller.audio.get("staff-desk-"+caller.call):
                    await source.capture_frame(rtc.AudioFrame(tone,16000,1,320))
            print("PASS urgent packet, staff acceptance and audible staff microphone",flush=True)
        else:
            reply = await speak("पुष्टि करें।","Confirm.","V-[A-F0-9]{10}","V-[A-F0-9]{10}")
            ref = re.search(r"V-[A-F0-9]{10}",reply).group()
            async with client.stream("GET","/api/staff/events",auth=auth) as stream:
                stream.raise_for_status()
                async for line in stream.aiter_lines():
                    if line.startswith("data: "):
                        assert any(r["reference"]==ref and r["visitType"]=="first consultation" and r["arrivalSupport"] is False
                                   for r in json.loads(line[6:]))
                        break
            print("PASS confirmed appointment and intake matched staff dashboard",flush=True)
            print("Synthetic booking:",ref,flush=True)
            if resume:
                print("Synthetic identity record:",os.getenv("TEST_IDENTITY_RECORD", "synthetic-" + draft),flush=True)


async def returning_journey(language, reference, stage):
    hindi = language == "hi-IN"
    auth = (os.environ["TEST_STAFF_LOGIN"],os.environ["TEST_STAFF_PASSWORD"])
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(httpx.AsyncClient(base_url="http://api:8000",timeout=60))
        active_call = await stack.enter_async_context(AsyncExitStack())
        async def verified_call(scope,hi,en,hi_match,en_match):
            await active_call.aclose()
            caller = Caller(client,language)
            active_call.push_async_callback(caller.close)
            await caller.connect()
            await caller.hear("कैसे मदद" if hindi else "help you today")
            await verify_by_voice(caller,auth,reference,scope,hi if hindi else en,hi_match if hindi else en_match)
            return caller
        if stage=="return":
            caller = await verified_call("reschedule","मेरा अपॉइंटमेंट बदलें।","Reschedule my appointment.",
                                         "समय बदलने के लिए","confirm to reschedule")
            await caller.say("पुष्टि करें।" if hindi else "Yes, I confirm.",reference)
            await caller.say("मुझे क्या लाना चाहिए?" if hindi else "What should I bring?",
                             "फोटो पहचान पत्र" if hindi else "photo ID")
            await verified_call("view","मेरे संदेश पढ़ें।","Read my messages.","समय में बदलाव","Time changed")
        elif stage=="cancel":
            caller = await verified_call("visit","मेरा अपॉइंटमेंट रद्द करें।","Cancel my appointment.",
                                         "रद्द करने के लिए","confirm to cancel")
            await caller.say("पुष्टि करें।" if hindi else "Yes confirm to cancel.",
                             "रद्द कर दिया गया है" if hindi else "has been cancelled")
        elif stage=="onsite":
            caller = await verified_call("visit","मेरा चेक इन करें।","Check me in.","चेक इन करने के लिए","confirm to check in")
            await caller.say("पुष्टि करें।" if hindi else "Confirm.","चेक इन हो गया" if hindi else "checked in")
            await caller.say("मेरे आगे कितने मरीज हैं?" if hindi else "What is my queue position?",
                             "आपसे आगे" if hindi else "ahead of you")
            for status in ["In progress","Completed"]:
                change=await client.post(f"/api/staff/visits/{reference}/status",auth=auth,json={"status":status})
                change.raise_for_status()
        if stage in {"onsite", "followup"}:
            caller = await verified_call("visit","फॉलो अप।","Follow up on my visit.","प्रशासनिक सहायता","request a callback")
            await caller.say("मुझे वापस फोन करें।" if hindi else "Request a callback.",
                             "अनुरोध रिसेप्शन को मिल गया" if hindi else "with reception")
            closure=await client.post(f"/api/staff/visits/{reference}/callback/close",auth=auth,json={"outcome":"Reached patient"})
            closure.raise_for_status()
        if stage in {"onsite", "followup", "records"}:
            for kind,status in [("billing","Settled"),("report","Ready for collection")]:
                change=await client.post(f"/api/staff/visits/{reference}/records",auth=auth,json={"kind":kind,"status":status})
                change.raise_for_status()
            caller=await verified_call("status","मेरे बिल की स्थिति क्या है?","What is my bill status?",
                                       "भुगतान हो चुका है","Settled")
            await caller.say("मेरी रिपोर्ट कहाँ है?" if hindi else "Where is my report?",
                             "लेने के लिए तैयार" if hindi else "Ready for collection")
        print("PASS",language,stage,"voice journey",flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--language",choices=["hi-IN","en-IN"],required=True)
    parser.add_argument("--urgent",action="store_true")
    parser.add_argument("--wait-fallback",action="store_true",help="Hear and verify the 90-second urgent handoff fallback")
    parser.add_argument("--resume",action="store_true",help="Disconnect during intake and verify on a new call")
    parser.add_argument("--reference",help="Disposable synthetic booking for returning-patient checks")
    parser.add_argument("--stage",choices=["return","cancel","onsite","followup","records"],default="return")
    args=parser.parse_args()
    if args.stage == "cancel" and not args.reference:
        parser.error("Cancellation needs a disposable --reference")
    if args.reference:
        asyncio.run(returning_journey(args.language,args.reference,args.stage))
    else:
        asyncio.run(journey(args.language,args.urgent,args.resume,args.wait_fallback))
