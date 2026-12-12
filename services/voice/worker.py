import asyncio
import os
import sys
from uuid import uuid4

import httpx
from livekit import agents, api, rtc
from livekit.agents import Agent, AgentSession, StopResponse, room_io
from livekit.plugins import sarvam, silero

from outcome import recovered_reply
from providers import ProviderError, check_startup

server = agents.AgentServer(num_idle_processes=1)


def prewarm(proc):
    # Runs in each job process before a call is assigned, after startup validation: load the local models once per process.
    if check_startup() == "local":
        from local_speech import load_models
        proc.userdata["local_models"] = load_models()


server.setup_fnc = prewarm


async def speech_providers(provider, language, models=None):
    # sarvam (default): cloud, streaming STT that can emit interim transcripts. local: offline, final-only (providers.CAPABILITIES).
    if provider == "local":
        from local_speech import LocalRecognizer, LocalSpeech, load_models
        decoder, voices = models or await asyncio.to_thread(load_models)
        return LocalRecognizer(language, decoder), LocalSpeech(language, voices)
    return (sarvam.STT(language=language, model="saaras:v3", mode="transcribe"),
            sarvam.TTS(target_language_code=language, model="bulbul:v3"))


class Receptionist(Agent):
    def __init__(self, room, language, vad):
        super().__init__(instructions="Speak only the verified booking response.")
        self.room = room
        self.pause_detector = vad
        self.hindi = language == "hi-IN"
        self.fallback_task = None
        self.triage_started = False

    async def announce_fallback(self, delay):
        await asyncio.sleep(delay)
        staff = self.room.remote_participants.get("staff-" + self.room.name)
        if staff and any(pub.kind == rtc.TrackKind.KIND_AUDIO and not pub.muted
                         for pub in staff.track_publications.values()):
            return
        self.session.say("अभी कोई कर्मचारी नहीं जुड़ा है। आपका अनुरोध खुला है। कॉल पर बने रहें या सीधे रिसेप्शन से संपर्क करें।"
                         if self.hindi else "There is no staff microphone connected right now. Your request is still open. "
                         "You can stay on this call or contact the front desk directly.")

    async def announce_triage(self):
        last = None
        messages = {
            "Waiting for triage nurse": ("The on-duty triage nurse has been requested.",
                                       "ड्यूटी पर तैनात ट्रायाज नर्स को बुलाया गया है।"),
            "Fallback open": ("Your request is still open with the supervisor. Stay on the call or contact the front desk directly.",
                              "आपका अनुरोध खुला है और सुपरवाइज़र के पास है। कॉल पर बने रहें या सीधे रिसेप्शन से संपर्क करें।"),
        }
        url = f"http://api:8000/internal/calls/{self.room.name}/transfer"
        async with httpx.AsyncClient(timeout=4) as client:
            while True:
                await asyncio.sleep(2)
                try:
                    response = await client.get(url, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]})
                    response.raise_for_status()
                    state = response.json()["status"]
                except httpx.HTTPError:
                    if last != "unavailable":
                        self.session.say("ट्रांसफ़र की स्थिति उपलब्ध नहीं है। सीधे रिसेप्शन से संपर्क करें।"
                                         if self.hindi else "Transfer status is unavailable. Please contact the front desk directly.")
                    last = "unavailable"
                    continue
                if state in ("Triage nurse joined", "Supervisor joined", "Resolved"):
                    return
                if state != last and state in messages:
                    self.session.say(messages[state][int(self.hindi)])
                last = state

    async def shutdown(self):
        if self.fallback_task:
            self.fallback_task.cancel()
            await asyncio.gather(self.fallback_task, return_exceptions=True)

    async def on_user_turn_completed(self, turn_ctx, new_message):
        body = {"call_id": self.room.name, "turn_id": str(uuid4()), "text": new_message.text_content}
        headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
        async with httpx.AsyncClient(timeout=55) as client:
            for attempt in range(2):
                try:
                    result = await client.post("http://api:8000/internal/turn", json=body, headers=headers)
                    result.raise_for_status()
                    data = result.json()
                    reply = data["reply"]
                    # Callers pause between their patient number and one-time code.
                    self.pause_detector.update_options(min_silence_duration=1.6 if data.get("awaiting_digits") else 0.55)
                    if data.get("triage") and not self.triage_started:
                        self.triage_started = True
                        if self.fallback_task:
                            self.fallback_task.cancel()
                            await asyncio.gather(self.fallback_task, return_exceptions=True)
                        self.fallback_task = asyncio.create_task(self.announce_triage())
                    if data.get("fallback_after") is not None and self.fallback_task is None:
                        self.fallback_task = asyncio.create_task(self.announce_fallback(data["fallback_after"]))
                    break
                except httpx.HTTPError:
                    if attempt:  # both sends failed: ask the API what became of this turn instead of guessing
                        reply = await recovered_reply(client, body["call_id"], body["turn_id"], headers, self.hindi)
        if reply:
            self.session.say(reply, allow_interruptions=True)
        raise StopResponse()


@server.rtc_session()
async def entry(ctx: agents.JobContext):
    await ctx.connect()
    patient = await ctx.wait_for_participant(identity="demo-" + ctx.room.name)
    phone = patient.metadata.startswith("phone:")
    language = "hi-IN" if patient.metadata.removeprefix("phone:")=="hi-IN" else "en-IN"
    vad = silero.VAD.load()
    recognizer, speech = await speech_providers(check_startup(), language, ctx.proc.userdata.get("local_models"))
    session = AgentSession(
        vad=vad,
        stt=recognizer,
        tts=speech,
        turn_detection="vad",
        **({"aec_warmup_duration":0.0} if phone else {}),
    )
    receptionist = Receptionist(ctx.room, language, vad)
    ctx.add_shutdown_callback(receptionist.shutdown)
    if phone:
        @session.on("conversation_item_added")
        def clear_interrupted_playback(event):
            if event.item.role=="assistant" and event.item.interrupted:
                asyncio.create_task(ctx.room.local_participant.publish_data(
                    b"clear",topic="vocura.phone.playback",reliable=True,destination_identities=[patient.identity]))
    await session.start(room=ctx.room, agent=receptionist,
                        room_options=room_io.RoomOptions(participant_identity=patient.identity))
    async def close_at_limit():
        await asyncio.sleep(15 * 60)
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
    deadline = asyncio.create_task(close_at_limit())
    async def stop_timer():
        deadline.cancel()
        await asyncio.gather(deadline, return_exceptions=True)
    ctx.add_shutdown_callback(stop_timer)
    if phone:
        greeting = ("नमस्ते। मैं वोक्यूरा की ए आई रिसेप्शनिस्ट हूँ। यह डेमो कॉल है। "
                    "आप मुझे बीच में रोककर स्टाफ से बात करने के लिए कह सकते हैं। "
                    "अपने रिकॉर्ड के लिए मरीज नंबर और एक बार का कोड तैयार रखें।" if language=="hi-IN" else
                    "Welcome to Vocura. I am your AI receptionist on this demo phone line. "
                    "You can interrupt me and say speak to staff at any time. "
                    "To check an existing appointment or record, have your patient number and one-time code ready.")
        session.say(greeting,allow_interruptions=True)
        return
    if language == "hi-IN":
        session.say("नमस्ते। मैं वोक्यूरा की ए आई रिसेप्शनिस्ट हूँ। यह डेमो कॉल है। पंजीकरण के लिए कहें, मैं नया मरीज हूँ। सहायता के लिए कभी भी कहें, स्टाफ से बात कराएँ।")
        return
    session.say("Welcome to Vocura. I am your AI receptionist. This is a synthetic patient session. You can say speak to staff at any time. If this is your first visit, say I am a new patient to register. To continue a saved registration, say resume my intake. Or ask me to book the next available general medicine appointment.")


if __name__ == "__main__":
    if sys.argv[1:2] != ["download-files"]:  # the image build runs download-files without credentials or models
        try:
            check_startup()
        except ProviderError as error:
            raise SystemExit(str(error)) from error
    agents.cli.run_app(server)
