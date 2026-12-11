import asyncio
import os
from uuid import uuid4

import httpx
from livekit import agents, api, rtc
from livekit.agents import Agent, AgentSession, StopResponse
from livekit.plugins import sarvam, silero

server = agents.AgentServer(num_idle_processes=1)


class Receptionist(Agent):
    def __init__(self, room, language):
        super().__init__(instructions="Speak only the verified booking response.")
        self.language = language
        self.room = room
        self.fallback_task = None
        self.triage_started = False

    async def announce_fallback(self, delay):
        await asyncio.sleep(delay)
        staff = self.room.remote_participants.get("staff-" + self.room.name)
        if staff and any(pub.kind == rtc.TrackKind.KIND_AUDIO and not pub.muted
                         for pub in staff.track_publications.values()):
            return
        if self.language=="hi-IN":
            self.session.say("अभी स्टाफ का माइक्रोफोन नहीं जुड़ा है। आपका अनुरोध खुला है। लाइन पर रहें या फ्रंट डेस्क से संपर्क करें।")
            return
        self.session.say("There is no staff microphone connected right now. Your request is still open. "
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
                                         if self.language == "hi-IN" else "Transfer status is unavailable. Please contact the front desk directly.")
                    last = "unavailable"
                    continue
                if state in ("Triage nurse joined", "Supervisor joined", "Resolved"):
                    return
                if state != last and state in messages:
                    self.session.say(messages[state][int(self.language == "hi-IN")])
                last = state

    async def shutdown(self):
        if self.fallback_task:
            self.fallback_task.cancel()
            await asyncio.gather(self.fallback_task, return_exceptions=True)

    async def on_user_turn_completed(self, turn_ctx, new_message):
        body = {"call_id": self.room.name, "turn_id": str(uuid4()), "text": new_message.text_content}
        headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
        async with httpx.AsyncClient(timeout=14) as client:
            for attempt in range(2):
                try:
                    result = await client.post("http://api:8000/internal/turn", json=body, headers=headers)
                    result.raise_for_status()
                    data = result.json()
                    reply = data["reply"]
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
                    reply = "I could not verify the booking status. Please ask the front desk to check."
        if reply:
            self.session.say(reply, allow_interruptions=True)
        raise StopResponse()


@server.rtc_session()
async def entry(ctx: agents.JobContext):
    async with httpx.AsyncClient(timeout=5) as client:
        result=await client.get(f"http://api:8000/internal/calls/{ctx.room.name}/language",
                                headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]})
        result.raise_for_status()
        language=result.json()["language"]
    session = AgentSession(
        vad=silero.VAD.load(),
        stt=sarvam.STT(language=language, model="saaras:v3"),
        tts=sarvam.TTS(target_language_code=language, model="bulbul:v3"),
        turn_detection="vad",
    )
    receptionist = Receptionist(ctx.room,language)
    ctx.add_shutdown_callback(receptionist.shutdown)
    await session.start(room=ctx.room, agent=receptionist)
    await ctx.connect()
    async def close_at_limit():
        await asyncio.sleep(15 * 60)
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
    deadline = asyncio.create_task(close_at_limit())
    async def stop_timer():
        deadline.cancel()
        await asyncio.gather(deadline, return_exceptions=True)
    ctx.add_shutdown_callback(stop_timer)
    await ctx.wait_for_participant()
    if language=="hi-IN":
        session.say("वोक्यूरा में आपका स्वागत है। मैं आपकी एआई रिसेप्शनिस्ट हूँ। यह एक डेमो कॉल है। अपॉइंटमेंट बुक करने के लिए मुझसे कहें।")
        return
    session.say("Welcome to Vocura. I am your AI receptionist. This is a synthetic patient session. Ask me to book the next available general medicine appointment.")


if __name__ == "__main__":
    agents.cli.run_app(server)
