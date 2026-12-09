import asyncio
import os
from uuid import uuid4

import httpx
from livekit import agents, rtc
from livekit.agents import Agent, AgentSession, StopResponse
from livekit.plugins import sarvam, silero

server = agents.AgentServer(num_idle_processes=1)


class Receptionist(Agent):
    def __init__(self, room):
        super().__init__(instructions="Speak only the verified booking response.")
        self.room = room
        self.fallback_task = None

    async def announce_fallback(self, delay):
        await asyncio.sleep(delay)
        staff = self.room.remote_participants.get("staff-" + self.room.name)
        if staff and any(pub.kind == rtc.TrackKind.KIND_AUDIO and not pub.muted
                         for pub in staff.track_publications.values()):
            return
        self.session.say("There is no staff microphone connected right now. Your request is still open. "
                         "You can stay on this call or contact the front desk directly.")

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
    session = AgentSession(
        vad=silero.VAD.load(),
        stt=sarvam.STT(language="en-IN", model="saaras:v3"),
        tts=sarvam.TTS(target_language_code="en-IN", model="bulbul:v3"),
        turn_detection="vad",
    )
    receptionist = Receptionist(ctx.room)
    ctx.add_shutdown_callback(receptionist.shutdown)
    await session.start(room=ctx.room, agent=receptionist)
    await ctx.connect()
    await ctx.wait_for_participant()
    session.say("Welcome to Vocura. I am your AI receptionist. This is a synthetic patient session. Ask me to book the next available general medicine appointment.")


if __name__ == "__main__":
    agents.cli.run_app(server)
