import asyncio
import logging
import os
import re
import sys
import time
from types import SimpleNamespace
from uuid import uuid4
from pathlib import Path

import httpx
from livekit import agents, api, rtc
from livekit.agents import Agent, AgentSession, StopResponse, room_io, stt, tts
from livekit.plugins import sarvam, silero

import sarvam_keys
from engine import speech_router
from engine.control_client import Control, dialer
from engine.session import Session
from engine.tracing import Reporter, TurnTimer, metrics_of, trace_id
from room_roles import room_role
from outcome import FALLBACK, deliver_turn
from providers import ProviderError, check_startup

# Loading the trust store on the audio loop can stall takeover callbacks.
# Share only TLS configuration. Each request still has its own client.
SERVICE_TLS = httpx.create_ssl_context()
# A 430 ms gap split a natural mid-phrase hesitation into two unrelated
# transcripts. Keep the 1.1 s final turn boundary and separate digit pause.
SPEECH_PAUSE = 0.52
HOLD_AFTER = 6.0  # Only fill an unusually long wait, at most once per call.
HOLD = ("One moment, please.", "एक पल रुकिए।")
# Speech that produced no turn is forgotten only after this long. It must outlast a slow local decode, or an early
# "yes" still being decoded would lose its interrupted mark.
FORGET_SPEECH = 8.0
# Quiet needed before speech that was cut off or lost is said again. It must outlast the 1.1 s turn end plus a slow local
# decode, or the repeat would start while the caller's words are still being decoded.
REPEAT_QUIET = 4.0
REPEATS = 2
# What is owed to the caller, in the order it is said again. Urgent text and receipts are kept until they have been heard.
URGENT, RECEIPT, OTHER = range(3)
SYNTHESIS_LIMIT = 10.0  # for one phrase
CUT_OFF = ("Sorry, I was cut off. Please say that again.", "माफ़ कीजिए, मेरी बात बीच में कट गई। कृपया फिर से कहिए।")
PLAYBACK = os.getenv("V2S_PLAYBACK") or "phrases"
if PLAYBACK not in ("phrases", "whole"):
    raise ValueError("V2S_PLAYBACK must be phrases or whole")
CONTROL_PUSH = os.getenv("V2S_CONTROL_PUSH") == "1"
CONTROL_CHECK = 10  # seconds between polls while the control link works

# LiveKit reserves a share of the available load per idle process while it
# dispatches a job. With one warm process simultaneous rooms can go unanswered.
idle_processes = int(os.getenv("VOCURA_VOICE_IDLE", "1"))
if not 1 <= idle_processes <= 6:
    raise ValueError("VOCURA_VOICE_IDLE must be between 1 and 6")
# Concurrent disk reads and cold ONNX initialization can exceed one
# minute. This deadline is for starting a process, never for a caller turn.
mixed_start = os.getenv("VOCURA_LOCAL_HINGLISH") == "1"
server = agents.AgentServer(num_idle_processes=idle_processes,
                            initialize_process_timeout=180 if mixed_start else 60)
STARTED = Path("/tmp/vocura-voice-warmed")


def prewarm(proc):
    # Runs in each job process before a call is assigned, after startup validation: load the local models once per process.
    if os.getenv("VOCURA_AUDIO_CHECKS") == "1":
        from acoustics import Classifier
        from providers import model_directory
        try:
            proc.userdata["classifier"] = Classifier(model_directory() / "yamnet.tflite")
        except Exception:
            logging.exception("Audio checks unavailable. Verify the pinned model. Continuing with speech.")
    if check_startup() in ("local", "hybrid"):
        import free_speech  # warm the provider imports before joining the room
        from local_speech import load_models
        # LiveKit replenishes idle processes even while active rooms are decoding.
        # Keep both languages ready, with fewer CPU threads per concurrent caller.
        proc.userdata["local_models"] = load_models(cpu_threads=2 if idle_processes > 1 else 4)
        if os.getenv("VOCURA_OVERLAP_REVIEW") == "1" and isinstance(proc.userdata["local_models"][0], dict):
            from speaker_split import load_separator, WEIGHTS
            from providers import model_directory
            try:
                proc.userdata["separator"] = load_separator(model_directory() / WEIGHTS)
            except Exception as exc:
                logging.warning("Overlap review disabled (%s). Check separator weights.", type(exc).__name__)

    # The SDK's HTTP probe reports registration even before any child
    # loads its models. Mark first successful startup only in Compose.
    if os.environ.get("VOCURA_STARTUP_PROBE") == "1":
        STARTED.touch()


server.setup_fnc = prewarm


def take_models(userdata, language):
    """Both decoders must remain available for mid-call language changes."""
    return userdata.pop("local_models", None)


async def speech_providers(provider, language, models=None):
    # sarvam (default): cloud, streaming STT that can emit interim transcripts. local: offline, final-only (providers.CAPABILITIES).
    if provider in ("local", "hybrid"):
        from local_speech import LocalRecognizer, LocalSpeech, load_models
        decoder, voices = models or await asyncio.to_thread(load_models)
        cloud = None
        # Browser locale selects reply language, not necessarily the caller's speech.
        auto = language == "en-IN" and os.getenv("VOCURA_HYBRID_AUTO_EN") == "1"
        if provider == "hybrid" and (language == "hi-IN" or auto):
            from free_speech import FreeSpeech
            cloud = FreeSpeech(language_code="unknown" if auto else "hi-IN")
        return LocalRecognizer(language, decoder, cloud=cloud), LocalSpeech(language, voices)
    return sarvam_speech(language)


def sarvam_speech(language, keys=None):
    # With a second key (SARVAM_API_KEY_2), a key that fails mid-call (for example out of credit) hands over to
    # the other one without dropping the call, and goes to the back of the queue for later calls (sarvam_keys).
    keys = sarvam_keys.in_order(keys or sarvam_keys.configured())
    recognizers = [sarvam.STT(language=language, model="saaras:v3", mode="transcribe", api_key=key) for key in keys]
    voices = [sarvam.TTS(target_language_code=language, model="bulbul:v3", api_key=key) for key in keys]
    if len(keys) == 1:
        return recognizers[0], voices[0]
    owner = {id(part): key for parts in (recognizers, voices) for part, key in zip(parts, keys)}

    def noted(event, part):
        if id(part) in owner:
            sarvam_keys.note(owner[id(part)], event.available)

    recognizer, speech = stt.FallbackAdapter(recognizers), tts.FallbackAdapter(voices)
    recognizer.on("stt_availability_changed", lambda event: noted(event, event.stt))
    speech.on("tts_availability_changed", lambda event: noted(event, event.tts))
    return recognizer, speech


async def replay(frames):
    for frame in frames:
        yield frame


async def no_caption():
    """Text for every phrase after the first, which already carried the caption of the whole reply."""
    return
    yield


class SpokenReply:
    """A finished Response in the shape engine.tracing reads from a LiveKit speech handle."""

    def __init__(self, response):
        self.response = response
        self.interrupted = False
        self.chat_items = []  # stays empty for an unknown playout, so that is never reported as spoken

    async def wait_for_playout(self):
        status = await self.response.wait()
        self.interrupted = status == "interrupted"
        if status == "unknown" or not self.response.played:
            return
        if self.interrupted:
            await self.response.played[-1][0].wait_for_playout()
        handle, synthesis = self.response.played[0]
        items = handle.chat_items
        self.chat_items = [SimpleNamespace(metrics={**metrics_of(items[-1] if items else None),
                                                    "tts_node_ttfb": synthesis, "stopped_speaking_at": time.time()})]


# Only while an actual communication check is pending. A transcript with
# any other word (especially "help", choking or breathing trouble) is a turn.
COUGH_CAPTION = re.compile(
    r"(?:[\s.,!?…\[\]()*।-]*(?:cough(?:ing|s)?|खाँसी|खांसी|खाँसना|खांसना|kha+nsi)"
    r"(?=$|[\s.,!?…\[\]()*।-]))+[\s.,!?…\[\]()*।-]*", re.I)


# A missing phase must never be mistaken for explicit hand-back.
TRANSFER_STATES = {
    None: (None,),
    "requested": ("Queued",),
    "accepted": ("Accepted", "Staff accepted"),
    "checking_audio": ("Staff microphone connected", "Staff joined"),
    "connected": ("Staff microphone connected", "Staff joined"),
    "connection_lost": ("Connection lost",),
    "fallback": ("Waiting for staff",),
    "resolved": ("Resolved",),
}


def validated_transfer(data):
    if not isinstance(data, dict) or "phase" not in data or "status" not in data:
        raise ValueError("Incomplete transfer state")
    phase = data["phase"]
    if phase is not None and not isinstance(phase, str):
        raise ValueError("Invalid phase")
    if data["status"] not in TRANSFER_STATES.get(phase, ()):
        raise ValueError("Inconsistent transfer status")
    return data["status"]


class Receptionist(Agent):
    def __init__(self, room, language, vad):
        super().__init__(instructions="Speak only the verified booking response.")
        self.room = room
        self.pause_detector = vad
        self.hindi = language == "hi-IN"
        self.monitor_task = None
        self.control = self.control_task = None
        self.transfer_phase = None
        self.media_paused = False
        self.takeovers = 0
        self.checked_in = False
        self.blank_timer = None
        self.audio_monitor = None
        self.audio_pending = False
        self.overlap = None
        self.turn_count = 0
        self.speech_epoch = 0
        self.hold_used = False
        self.v2 = Session(room.name, self.synthesize, self, self.send, whole=PLAYBACK == "whole")
        self.v2.model_warm()  # prewarm loaded the models before this call was assigned
        self.utterance = str(uuid4())
        self.quiet_since = 0.0  # None while the caller is speaking
        self.phone = None  # the caller's identity on a phone call, whose bridge buffers audio
        self.clearing = set()
        self.early_observers = []
        self.owed = []  # openings and replies that may not have been heard, sorted by kind
        self.offered = False  # the latest reply asked for a yes
        self.asked_emergency = False  # the latest reply was "Is this an emergency?" and nobody has answered it yet
        self.unheard_question = False
        self.drops = 0  # times the caller's connection was lost
        self.delivering = set()
        self.recognizer = self.speaker = None
        self.language_revision = 0
        self.awaiting_digits = False
        self.conversational = False
        self.transfer_known = False
        self.private = False
        self.mixed_opening = True
        self.timings = Reporter(self.report_timing)

    async def synthesize(self, phrase):
        began = time.monotonic()
        async with asyncio.timeout(SYNTHESIS_LIMIT), self.session.tts.synthesize(phrase) as stream:
            frames = [event.frame async for event in stream]
        return frames, time.monotonic() - began

    async def play(self, audio, protected):
        frames, synthesis = audio
        response = self.v2.playback.current
        if not response.played:
            response.over_caller = self.utterance in self.v2.interruption.utterances  # they had already begun to speak
        # Urgent wording stays interruptible, so words spoken over it still become a turn.
        handle = self.session.say(no_caption() if response.played else response.text, audio=replay(frames),
                                  allow_interruptions=not response.id.startswith("welcome"),
                                  add_to_chat_ctx=response.turn_id is not None)
        response.played.append((handle, synthesis))
        await handle.wait_for_playout()
        if handle.interrupted:
            self.v2.playback.stop(cut=True)
        return not handle.interrupted

    def flush(self):
        if self.phone:
            task = asyncio.create_task(self.room.local_participant.publish_data(
                b"clear", topic="vocura.phone.playback", reliable=True, destination_identities=[self.phone]))
            self.clearing.add(task)
            task.add_done_callback(self.clearing.discard)
        self.session.interrupt(force=True)

    async def send(self, event):
        turn = event["turn_id"]
        logging.info("Playback %s %s", trace_id(turn) if turn else "-", event["kind"])

    def prompt(self, text, notice=False):
        """Speech that is not the reply to a turn, so it never changes whether that reply was heard."""
        return self.v2.say(f"p:{uuid4()}", text, tracked=False, notice=notice)

    def deliver(self, name, text, kind=OTHER, *, turn_id=None, question=False, unconfirmed=False, generation=None):
        """Say an opening line or a reply. The caller of this passes the result to `owe` if it must not be lost."""
        said = SimpleNamespace(name=name, text=text, kind=kind, question=question, repeats=0, options=dict(
            turn_id=turn_id, protected=kind == URGENT, unconfirmed=unconfirmed, lasting=not question))
        said.response = self.v2.say(name, text, generation=generation, **said.options)
        return said

    def owe(self, said):
        """Only the newest ordinary reply is owed."""
        kept = [item for item in self.owed if said.kind != OTHER or item.kind != OTHER]
        self.owed = sorted(kept + [said], key=lambda item: item.kind)

    def say_again(self):
        """Runs after every poll. What was refused, lost with the connection or cut off by a noise is said once it is
        possible again. An offer never is: the caller is asked to repeat, unless that has just been done."""
        if (self.human_in_control() or self.v2.playback.busy or self.quiet_since is None
                or time.monotonic() - self.quiet_since < REPEAT_QUIET):
            return
        for said in self.owed[:]:
            status = said.response.status if said.response else "unknown"
            if status == "completed" or (status == "interrupted" and said.name == "greeting"):
                self.owed.remove(said)
            elif not said.question:
                self.repeat(said)
            elif self.checked_in or self.prompt(CUT_OFF[int(self.hindi)]):
                self.owed.remove(said)

    def say_first(self):
        """The caller's words became a turn. What they cut off or missed is said now, so that the answer to those words
        waits behind it: urgent text unless all of it was heard, a receipt unless its first sentence was, and an
        ordinary statement only if it began over their words. Not a question, which their words may answer."""
        for said in self.owed[:]:
            response, status = said.response, said.response.status if said.response else "unknown"
            unheard = status == "interrupted" and response.last_completed is None
            if said.kind == OTHER:
                again = (unheard and said.name != "greeting" and not said.question and not said.text.endswith("?")
                         and (not response.played or response.over_caller))
            elif status is None:
                continue  # still waiting its turn or playing
            else:
                again = unheard or status == "unknown" or (said.kind == URGENT and status != "completed")
            if again:
                self.repeat(said)
            else:
                self.owed.remove(said)

    def repeat(self, said):
        if said.repeats >= REPEATS:
            self.owed.remove(said)
            return
        # Once this has been heard, nothing else would show that a later offer was not.
        hides = not self.v2.playback.heard and self.v2.playback.reply is not said.response
        if response := self.v2.say(f"{said.name}:{said.repeats + 1}", said.text, **said.options):
            said.response = response
            said.repeats += 1
            self.unheard_question |= hides

    def next_utterance(self):
        self.utterance = str(uuid4())
        if self.quiet_since is None:
            self.v2.speech(self.utterance)

    def follow_media(self, patient):
        room, v2 = self.room, self.v2

        def lost():
            v2.media_lost()
            self.drops += 1
            self.checked_in = False
            if self.quiet_since is None:
                self.quiet_since = time.monotonic()  # the end of that speech may never be reported

        def back():
            v2.media_registered()
            if self.quiet_since is not None:
                self.quiet_since = time.monotonic()  # they need a moment to hear us again before anything is repeated
        room.on("reconnecting", lost)
        # Our own link can return while the caller is still away. Nothing may be said to an empty room.
        room.on("reconnected", lambda: back() if patient in room.remote_participants else None)
        room.on("participant_disconnected",
                lambda person: lost() if person.identity == patient else None)
        room.on("participant_connected",
                lambda person: back() if person.identity == patient else None)
        v2.media_registered()

    def set_language(self, code):
        if self.recognizer is None or code not in ("hi-IN", "en-IN"):
            return
        if self.hindi != (code == "hi-IN"):
            self.recognizer.set_language(code)
            self.speaker.update_options(target_language_code=code)
            self.hindi = code == "hi-IN"
            self.language_revision += 1

    def apply_privacy(self, data):
        self.private = data.get("cloudAllowed") is not True
        digits = data.get("awaiting_digits")
        # A resumed call can start with a readback even at worker turn zero.
        # A later public poll must not reopen the experimental decoder.
        if self.private or digits or data.get("reviewFirst") or data.get("welcome") or data.get("phase"):
            self.mixed_opening = False
        if isinstance(digits, bool):
            self.listen_for(digits, data.get("conversational") is True)

    def listen_for(self, digits, conversational):
        # Keep awaiting_digits as the privacy gate even on an ordinary aside.
        if (digits, conversational) == (self.awaiting_digits, getattr(self, "conversational", False)):
            return
        self.awaiting_digits = digits
        self.conversational = conversational
        self.pause_detector.update_options(
            min_silence_duration=1.6 if digits and not conversational else SPEECH_PAUSE)

    async def authorize_audio(self):
        """Check immediately before each hybrid upload, including key failover."""
        if not self.cloud_allowed():
            return False
        try:
            async with httpx.AsyncClient(timeout=0.8, verify=SERVICE_TLS) as client:
                response = await client.get(f"http://api:8000/internal/calls/{self.room.name}/transfer",
                                            headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]})
                response.raise_for_status()
                data = response.json()
                validated_transfer(data)
                self.apply_privacy(data)
                return data["phase"] is None and self.cloud_allowed()
        except (httpx.HTTPError, ValueError, KeyError):
            return False

    def cloud_allowed(self):
        return self.transfer_known and not self.private and not self.awaiting_digits and not self.human_in_control()

    def can_listen(self):
        return (self.v2.ready and self.transfer_phase is None and not self.human_in_control()
                and self.session.agent_state == "listening" and not self.v2.playback.busy)

    async def audio_check(self, cue, publication):
        if self.audio_pending:
            return
        try:
            await self._audio_check(cue, publication)
        finally:
            self.audio_pending = False

    async def _audio_check(self, cue, publication):
        # The API also checks typed replies, call state, elapsed time and prior actions.
        url = f"http://api:8000/internal/calls/{self.room.name}/audio-check"
        headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
        takeovers = self.takeovers
        before = self.turn_count, takeovers, self.drops

        def over():
            """They spoke, staff took over, or the connection dropped: their silence says nothing."""
            return (before != (self.turn_count, self.takeovers, self.drops) or publication.muted
                    or not self.can_listen())
        try:
            async with httpx.AsyncClient(timeout=4, verify=SERVICE_TLS, headers=headers) as client:
                async def post(body):
                    result = await client.post(url, json=body)
                    result.raise_for_status()
                    data = result.json()
                    if not isinstance(data, dict) or data.get("action") not in ("ask", "review", "ignore"):
                        raise ValueError("Invalid audio check")
                    if data["action"] == "ask" and type(data.get("check_id")) is not int:
                        raise ValueError("Missing check identifier")
                    return data
                outcome = await post({"cue": cue})
                if outcome["action"] != "ask" or over():
                    return
                words = ("क्या आप मुझे सुन पा रहे हैं? कृपया जवाब दें। जवाब नहीं मिला तो मैं स्टाफ को बुलाऊँगी।"
                         if self.hindi else "Can you hear me? Please respond. If I don't hear back, I'll ask staff to help.")
                asked = self.prompt(words)
                if not asked:
                    return
                self.checked_in = self.audio_pending = True
                if await asked.wait() == "unknown":
                    self.checked_in = False
                    return
                await asyncio.sleep(12)
                if over():
                    return
                # VAD alone can be background talk, coughing or an unfinished
                # utterance. Give the transcript time to arrive, but never let
                # an open microphone silently dismiss an unanswered check.
                if self.session.user_state == "speaking":
                    await asyncio.sleep(8)
                    if over():
                        return
                outcome = await post({"cue": cue, "check_id": outcome["check_id"]})
                if outcome["action"] == "review" and takeovers == self.takeovers and not self.human_in_control():
                    self.prompt("मैंने स्टाफ को मदद के लिए बुलाया है।" if self.hindi else
                                "I have asked staff to help. Please stay on the call.")
        except (httpx.HTTPError, ValueError):
            logging.warning("Audio check could not be confirmed by the API")
            if self.audio_pending and not over() and self.session.user_state != "speaking":
                self.prompt(FALLBACK[self.hindi])

    def blank_repair(self):
        """Capture only public state. Never turn an empty decode into a patient turn."""
        if (not self.transfer_known or self.transfer_phase or self.private or self.awaiting_digits
                or self.checked_in or self.audio_pending or self.delivering or self.human_in_control()):
            return None
        snapshot = self.speech_epoch, self.turn_count, self.takeovers

        def current():
            return (snapshot == (self.speech_epoch, self.turn_count, self.takeovers)
                    and self.transfer_known and not self.private and not self.awaiting_digits
                    and not self.checked_in and not self.audio_pending and not self.delivering
                    and self.session.user_state != "speaking" and self.can_listen())

        def repeat():
            self.blank_timer = None
            if current():
                text = ("मुझे साफ़ सुनाई नहीं दिया। फिर से बोलिए या स्टाफ कहें।" if self.hindi else
                        "I couldn't hear that clearly. Please repeat it or say staff.")
                self.checked_in = self.prompt(text) is not None

        def schedule():
            if current() and not self.blank_timer:
                self.blank_timer = asyncio.get_running_loop().call_later(1.2, repeat)

        return schedule

    def check_in(self, event, phone=False):
        if event.new_state == "speaking":
            self.speech_epoch += 1
            if self.quiet_since is not None and time.monotonic() - self.quiet_since > FORGET_SPEECH:
                self.next_utterance()
            self.quiet_since = None
            self.v2.speech(self.utterance)
            if self.blank_timer:
                self.blank_timer.cancel()
                self.blank_timer = None
            return
        if self.quiet_since is None:
            self.quiet_since = time.monotonic()
        # One gentle prompt per quiet stretch. Silence alone never determines urgency.
        if (event.new_state != "away" or self.checked_in or self.transfer_phase is not None
                or self.human_in_control() or self.session.agent_state != "listening" or self.v2.playback.busy):
            return
        if self.hindi:
            words = "मैं लाइन पर हूँ। स्टाफ से बात करने के लिए स्टाफ कहें।"
            if not phone:
                words += " आप यहाँ लिख भी सकते हैं।"
        else:
            words = "I am still here. Say staff to ask for a person."
            if not phone:
                words += " You can also type on this call."
        self.checked_in = self.prompt(words) is not None

    def takeover_mic(self):
        return any(room_role(person.identity,self.room.name) == "takeover" and
                   any(pub.source == rtc.TrackSource.SOURCE_MICROPHONE and not pub.muted
                       for pub in person.track_publications.values())
                   for person in self.room.remote_participants.values())

    def suspend_reception(self):
        if not self.media_paused:
            self.media_paused = True
            self.takeovers += 1
            self.session.input.set_audio_enabled(False)
            self.owed.clear()
            self.v2.mute()

    def sync_media(self,*_):
        if self.takeover_mic():
            if self.media_paused and self.v2.playback.busy:
                self.v2.playback.stop(hard=True)  # a notice about the staff line, now that staff are back
            self.suspend_reception()

    def announce_observer(self,person):
        mode = room_role(person.identity,self.room.name)
        if mode in ("listen","join") and not self.takeover_mic():
            if not self.v2.ready:
                self.early_observers.append(person)
            elif mode == "listen":
                self.prompt("स्टाफ का एक सदस्य अब कॉल सुन रहा है।" if self.hindi else "A staff member is now listening.", notice=True)
            else:
                self.prompt("स्टाफ का एक सदस्य बातचीत में शामिल हुआ है।" if self.hindi else "A staff member has joined the conversation.", notice=True)

    def follow_control(self, started, leave):
        """Let the API push control changes. leave() ends this job once a newer worker has the call."""
        self.control = Control(dialer("http://api:8000", self.room.name, os.environ["SERVICE_TOKEN"]),
                               self.control_changed, self.control_lost, lambda: self.control_replaced(leave), started=started)
        self.control_task = asyncio.create_task(self.control.run())

    def control_changed(self, facts, epoch, revision):
        validated_transfer(facts)
        if not self.v2.epoch or (facts["phase"] == self.transfer_phase and not self.human_in_control()):
            # This worker's own number, or staff who came and went while the link was down: nothing to cut off.
            self.v2.epoch = max(self.v2.epoch, epoch)
        self.update_transfer(facts["phase"], epoch)
        self.set_language(facts.get("language"))
        self.apply_privacy(facts)
        self.transfer_known = True
        logging.info("Control applied revision=%s phase=%s", revision, facts["phase"])

    def control_lost(self):
        self.transfer_known = False  # until the next poll

    def control_replaced(self, leave):
        """Two receptionists must never answer one caller: this one is silent for good."""
        if self.monitor_task:
            self.monitor_task.cancel()
        self.transfer_known = False
        self.suspend_reception()
        self.v2.closed = True
        self.v2.playback.stop(hard=True)  # also a notice
        leave()

    def service_headers(self):
        return {"X-Service-Token": os.environ["SERVICE_TOKEN"], **(self.control.identity if self.control else {})}

    async def monitor_transfer(self,greeting):
        """greeting(first_time, welcome) builds the opening line from what the API knows about this caller."""
        last = line = None  # the latest state dealt with, and the announcement of it if there was one
        retries = 0
        first_status = True
        unavailable = False
        asked = 0.0
        messages = {
            "Staff accepted": ("A staff member has accepted and is connecting.", "कर्मचारी ने अनुरोध स्वीकार किया है और जुड़ रहे हैं।"),
            "Accepted": ("A staff member has accepted and is connecting.", "कर्मचारी ने अनुरोध स्वीकार किया है और जुड़ रहे हैं।"),
            "Connection lost": ("The staff connection was lost. Please stay on the call while staff reconnect.",
                                "कर्मचारी से संपर्क टूट गया है। कृपया कॉल पर बने रहें।"),
            "Waiting for staff": ("Your request is still open with our staff. Please stay on the call.",
                                  "आपका अनुरोध अभी भी हमारे स्टाफ के पास खुला है। कृपया कॉल पर बने रहें।"),
        }
        url = f"http://api:8000/internal/calls/{self.room.name}/transfer"
        async with httpx.AsyncClient(timeout=4, verify=SERVICE_TLS) as client:
            while True:
                if (self.control and self.control.connected and not first_status and not unavailable
                        and time.monotonic() - asked < CONTROL_CHECK):
                    data = self.control.facts  # applied when it was pushed
                    self.update_transfer(data["phase"])  # a staff microphone may have gone since
                    self.say_again()
                    last, line, retries = self.announce_transfer(data["status"], last, line, retries, messages)
                    await asyncio.sleep(2)
                    continue
                try:
                    revision, pushed = self.language_revision, self.control and self.control.revision
                    response = await client.get(url, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]})
                    response.raise_for_status()
                    data = response.json()
                    state = validated_transfer(data)
                except (httpx.HTTPError, ValueError):
                    self.transfer_known = False
                    if not unavailable:
                        logging.warning("Transfer state unavailable. Keeping previous media controls.")
                    unavailable = True
                    self.say_again()
                    await asyncio.sleep(2)
                    continue
                if self.control and self.control.revision != pushed:
                    continue  # a change was pushed after this answer was asked for
                asked = time.monotonic()
                if self.control:
                    self.control.polled(data)
                if unavailable:
                    logging.info("Transfer monitoring restored")
                    unavailable = False
                resuming = self.media_paused
                self.update_transfer(data["phase"])
                # Recover after a lost POST or worker replacement. An older
                # poll must not undo the switch just applied by a turn.
                if revision == self.language_revision:
                    self.set_language(data.get("language"))
                self.apply_privacy(data)
                self.transfer_known = True
                self.say_again()
                opened = None
                if first_status and not resuming:
                    # A replacement worker may start in the middle of a human or urgent call.
                    if state is None and not self.human_in_control():
                        self.unheard_question |= data.get("reviewFirst") is True
                        opened = self.deliver("greeting", greeting(data.get("firstTime"), data.get("welcome")))
                    elif data.get("welcome") and not self.human_in_control():
                        # Staff were asked for as the call opened (said it was urgent while waiting in line, or called
                        # back after hanging up while waiting for staff): say so, with the disclosure.
                        opened = self.deliver("welcome", greeting(False, data["welcome"]), URGENT)
                first_status = opened is not None and opened.response is None  # not connected yet: try again
                if opened and opened.response and (opened.kind == URGENT or not self.owed):
                    self.owe(opened)
                last, line, retries = self.announce_transfer(state, last, line, retries, messages)
                await asyncio.sleep(2)

    def announce_transfer(self, state, last, line, retries, messages):
        """Say a new state once. -> the latest state dealt with, its announcement if any, and how often it was repeated."""
        # An urgent request starts open to every desk; the reply already told the caller staff are coming.
        opening = state == "Waiting for staff" and last in (None, "Queued")
        # Nobody answered "Is this an emergency?", so no reply has told them.
        words = NO_ANSWER if opening and self.asked_emergency else None if opening else messages.get(state)
        # The connection dropped while it played, or it could not be synthesised.
        lost = line is not None and line.status == "unknown" and retries < REPEATS
        if (state != last or lost) and words and not self.takeover_mic():
            said = self.prompt(words[int(self.hindi)], notice=True)
            return (state, said, retries + 1 if state == last else 0) if said else (last, line, retries)
        return (state, None, retries) if state != last else (last, line, retries)

    def update_transfer(self, phase, epoch=None):
        self.transfer_phase = phase
        if phase in ("checking_audio", "connected", "connection_lost", "resolved"):
            self.suspend_reception()
        back = self.media_paused and phase is None and not self.takeover_mic()
        if back:
            self.session.input.set_audio_enabled(True)
            self.media_paused = False
        self.v2.snapshot(self.v2.epoch if epoch is None else epoch, muted=self.human_in_control())
        if back:
            self.prompt("इंतज़ार के लिए धन्यवाद, मैं फिर से आपके साथ हूँ।" if self.hindi else "Thank you for waiting. I'm back with you.")
        if self.v2.ready:
            waiting, self.early_observers = self.early_observers, []
            for person in waiting:
                if person.identity in self.room.remote_participants:
                    self.announce_observer(person)

    async def report_overlap(self, turn_id, tracks):
        url = f"http://api:8000/internal/calls/{self.room.name}/overlap-check"
        async with httpx.AsyncClient(timeout=2, verify=SERVICE_TLS) as client:
            result = await client.post(url, headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                                       json={"turn_id":turn_id, "tracks":tracks})
            result.raise_for_status()

    async def report_timing(self, body):
        async with httpx.AsyncClient(timeout=2, verify=SERVICE_TLS) as client:
            result = await client.post(f"http://api:8000/internal/calls/{self.room.name}/timing",
                                       headers=self.service_headers(), json=body)
            result.raise_for_status()

    async def shutdown(self):
        self.transfer_known = False
        if self.control_task:
            self.control_task.cancel()
            await asyncio.gather(self.control_task, return_exceptions=True)
        await self.v2.close()
        if self.blank_timer:
            self.blank_timer.cancel()
            self.blank_timer = None
        if self.overlap:
            await self.overlap.close()
        if self.audio_monitor:
            await self.audio_monitor.close()
        if self.monitor_task:
            self.monitor_task.cancel()
            await asyncio.gather(self.monitor_task, return_exceptions=True)
        await self.timings.close()

    def human_in_control(self):
        return self.media_paused or self.takeover_mic() or self.transfer_phase in ("checking_audio","connected","connection_lost","resolved")

    async def on_user_turn_completed(self, turn_ctx, new_message):
        if self.human_in_control():
            raise StopResponse()
        # Local ASR may caption the very sound that started this check. It
        # cannot answer the question, restart the deadline or trip the model.
        if self.audio_pending and COUGH_CAPTION.fullmatch(new_message.text_content or ""):
            self.next_utterance()
            raise StopResponse()
        turn = self.v2.final(self.utterance, new_message.text_content or "")
        self.next_utterance()
        if turn is None:
            raise StopResponse()
        generation = self.v2.generation
        self.checked_in = False
        self.turn_count += 1
        offered = self.offered
        body = {"call_id": self.room.name, "turn_id": str(uuid4()), "text": turn.text}
        if self.recognizer is not None:
            body["bilingual"] = True
        if self.delivering or self.unheard_question or turn.interrupted:
            body["interrupted"] = True
        self.unheard_question = self.asked_emergency = False
        self.say_first()
        clock = TurnTimer(body["turn_id"], new_message)
        spoken = None
        number = self.turn_count
        headers = self.service_headers()
        # An old response cannot re-enter a call even after explicit hand-back.
        before = self.takeovers
        epoch = self.speech_epoch

        def interrupted():
            return self.takeovers != before or self.human_in_control()

        pending_offer = conversational = triage = False

        def received(data):
            nonlocal pending_offer, conversational, triage
            triage = data.get("triage") is True
            conversational = data.get("conversational") is True
            pending_offer = self.offered = data.get("pending_offer") is True and not triage
            if pending_offer or data.get("triage") or data.get("awaiting_digits"):
                self.mixed_opening = False
            if not interrupted() and number == self.turn_count:
                self.set_language(data.get("language"))

        async def hold():
            await asyncio.sleep(HOLD_AFTER)
            if (not self.hold_used and number == self.turn_count
                    and not interrupted() and epoch == self.speech_epoch
                    and self.session.user_state != "speaking"):
                self.hold_used = clock.hold = self.prompt(HOLD[int(self.hindi)]) is not None

        # Keep delivery in the caller task so cancellation cannot orphan a retry.
        self.delivering.add(number)
        timer = asyncio.create_task(hold())
        clock.asked()
        try:
            async with httpx.AsyncClient(timeout=15, verify=SERVICE_TLS) as client:
                reply, digits = await deliver_turn(client, body, headers, self.hindi, interrupted, received)
        finally:
            clock.answered()
            self.delivering.discard(number)
            timer.cancel()
            await asyncio.gather(timer, return_exceptions=True)
        if digits is not None and not interrupted():
            if self.overlap:
                self.overlap.committed(body["text"], body["turn_id"])
            if number == self.turn_count:
                self.listen_for(digits, conversational)
        if number == self.turn_count:
            self.asked_emergency = reply.endswith(EMERGENCY)
        if reply and not interrupted():
            # The caller can start answering while the server is still
            # preparing a question. Do not read a stale prompt over them or
            # interpret their next "yes" as agreement to an unheard offer.
            # Keep urgent guidance, receipts and uncertain outcomes audible.
            question, late = bool(digits or pending_offer) and not triage, number != self.turn_count
            if not (question and late):
                # A late reply to an older turn must not hide that the newer one was missed.
                if late and not self.v2.playback.heard:
                    self.unheard_question = True
                stale = question and (epoch != self.speech_epoch or generation != self.v2.generation)
                # The API does not mark receipts. The answer to an offer is one, unless it asks for something else.
                receipt = reply in FALLBACK or (offered and not question and not reply.endswith("?"))
                kind = URGENT if triage else RECEIPT if receipt else OTHER
                said = self.deliver(f"r:{body['turn_id']}", reply, kind, turn_id=body["turn_id"], question=question,
                                    unconfirmed=triage or reply in FALLBACK, generation=-1 if stale else None)
                if said.response:
                    spoken = SpokenReply(said.response)
                if not (late and said.response):
                    self.unheard_question = said.response is None
                if kind != OTHER or not late:
                    self.owe(said)
        self.timings.finish(clock, spoken)
        raise StopResponse()


def room_options(identity):
    # The browser client leaves and rejoins at once when its media link fails. Closing the session on that would leave the
    # caller with a silent line. The server closes the room itself once it is empty.
    return room_io.RoomOptions(participant_identity=identity, close_on_disconnect=False)


# The same questions as ENDS in services/api/one_word.py (change both together).
EMERGENCY = ("Is this an emergency? Please say yes or no.", "क्या यह इमरजेंसी है? कृपया हाँ या नहीं कहिए।")
NO_ANSWER = ("I have requested a staff member. Please stay on the call. If it is an emergency, call 112.",
             "मैंने स्टाफ को बुलाया है। कृपया कॉल पर बने रहें। आपात स्थिति हो तो 112 पर कॉल करें।")


@server.rtc_session()
async def entry(ctx: agents.JobContext):
    started = round(time.time() * 1000)
    await ctx.connect()
    patient = await ctx.wait_for_participant(identity="demo-" + ctx.room.name)
    phone = patient.metadata.startswith("phone:")
    language = "hi-IN" if patient.metadata.removeprefix("phone:")=="hi-IN" else "en-IN"
    vad = silero.VAD.load(min_silence_duration=SPEECH_PAUSE)
    recognizer, speech = await speech_providers(check_startup(), language, take_models(ctx.proc.userdata, language))
    session = AgentSession(
        vad=vad,
        stt=recognizer,
        tts=speech,
        # Local recognition has no partial words. Yield to sustained voice,
        # but still allow a mid-sentence hesitation before closing the turn.
        turn_handling={"turn_detection":"vad", "endpointing":{"min_delay":1.1},
                       "interruption":{"enabled":True, "min_duration":0.32, "min_words":0,
                                       "discard_audio_if_uninterruptible":False,
                                       # A stopped phrase never resumes: engine/playback.py has already ended it.
                                       "resume_false_interruption":False}},
        user_away_timeout=18.0,
        # Server warmup drops early microphone frames during the greeting.
        # Browser echo cancellation stays on at capture, including on reconnect.
        aec_warmup_duration=0.0,
    )
    receptionist = Receptionist(ctx.room, language, vad)
    if hasattr(recognizer, "set_language"):
        receptionist.recognizer, receptionist.speaker = recognizer, speech
        # Only try the optional model at the start of a known public
        # interaction. Never change how later confirmations are recognized.
        recognizer.allow_mixed = lambda: (receptionist.mixed_opening and receptionist.turn_count < 2
                                          and recognizer.public_turn() and not receptionist.delivering)
        recognizer.public_turn = lambda: (
            receptionist.transfer_known and receptionist.transfer_phase is None
            and not receptionist.media_paused and not receptionist.private
            and not receptionist.awaiting_digits)
    if hasattr(recognizer, "on_blank"):
        recognizer.on_blank = receptionist.blank_repair
    if hasattr(recognizer, "allow_short"):
        # The decoder thread reads only flags. Keep an unknown call or
        # transfer on full context. This never changes upload permissions.
        recognizer.allow_private_window = lambda: (
            receptionist.transfer_known and receptionist.transfer_phase is None
            and not receptionist.media_paused and (receptionist.private or receptionist.awaiting_digits))
        recognizer.collecting_digits = lambda: (
            receptionist.awaiting_digits and not receptionist.conversational and recognizer.allow_private_window())
        recognizer.allow_short = lambda: (receptionist.transfer_known and not receptionist.private
                                         and not receptionist.awaiting_digits)
    if getattr(recognizer, "cloud", None) is not None:
        recognizer.cloud.allowed = receptionist.cloud_allowed
        recognizer.cloud.authorize = receptionist.authorize_audio
    if "separator" in ctx.proc.userdata and hasattr(recognizer, "observe"):
        from speaker_split import OverlapReview
        from local_speech import LocalRecognizer
        reviewer = LocalRecognizer("en-IN", recognizer.decoder)
        receptionist.overlap = OverlapReview(ctx.proc.userdata["separator"], reviewer,
            lambda: not receptionist.human_in_control() and not receptionist.awaiting_digits,
            receptionist.report_overlap)
        # Capture only while the original turn is public. A queued handoff
        # closes the cloud gate. Rechecking that turn stays entirely local.
        def observe(text, pcm, parts=None):
            if receptionist.cloud_allowed():
                receptionist.overlap.observe(text, pcm, parts)
            else:
                receptionist.overlap.clear()
        recognizer.observe = observe
        recognizer.separator = ctx.proc.userdata["separator"]
        # Only for public local decodes with the independent second-speaker
        # review available. Never upload extra audio for this check.
        recognizer.recheck = lambda: (receptionist.transfer_known and not receptionist.private
                                      and not receptionist.awaiting_digits and not receptionist.media_paused
                                      and receptionist.transfer_phase is None
                                      and (receptionist.overlap.task is None
                                           or receptionist.overlap.task.done()))
    ctx.add_shutdown_callback(receptionist.shutdown)
    session.on("user_state_changed",lambda event: receptionist.check_in(event,phone))
    if phone:
        receptionist.phone = patient.identity
    await session.start(room=ctx.room, agent=receptionist,
                        room_options=room_options(patient.identity))
    receptionist.follow_media(patient.identity)
    if ctx.proc.userdata.get("classifier") is not None:
        from acoustics import Monitor
        receptionist.audio_monitor = Monitor(ctx.proc.userdata["classifier"], receptionist.can_listen,
                                             receptionist.audio_check)
        receptionist.audio_monitor.start(ctx.room, patient)
    for event in ("track_published","track_unmuted","track_subscribed"):
        ctx.room.on(event,receptionist.sync_media)
    ctx.room.on("participant_connected",receptionist.announce_observer)
    receptionist.sync_media()
    async def close_at_limit():
        await asyncio.sleep(15 * 60)
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
    deadline = asyncio.create_task(close_at_limit())
    async def stop_timer():
        deadline.cancel()
        await asyncio.gather(deadline, return_exceptions=True)
    ctx.add_shutdown_callback(stop_timer)
    # One honest line says this is the hospital's virtual receptionist; after that it simply works like the desk.
    def greeting(first_time=False, welcome=None):
        # A replacement worker can open after a language change. The room's
        # participant metadata still contains the initial browser locale.
        hi = receptionist.hindi
        hospital = os.environ.get("HOSPITAL_NAME_HI" if hi else "HOSPITAL_NAME") or (
            "अस्पताल" if hi else "the hospital")
        # A caller whose last call dropped mid-request is offered to carry on; a first-time caller hears what the
        # receptionist can do. The disclosure and the staff line are always said.
        intro = (f"नमस्ते। मैं {hospital} की वर्चुअल रिसेप्शनिस्ट हूँ।" if hi else
                 f"Hello, I'm the virtual receptionist for {hospital}.")
        ask = welcome or ("बताइए, कैसे मदद करूँ?" if hi else "How can I help you today?")
        if first_time and not welcome:
            ask = ("मैं अपॉइंटमेंट और जानकारी में मदद कर सकती हूँ। " if hi else "I handle appointments and hospital information. ") + ask
        if receptionist.audio_monitor:
            intro += (" जवाब देने में दिक्कत के संकेतों के लिए ऑडियो की जाँच होती है।" if hi else
                      " I check audio for signs you need help responding.")
        staff = ("स्टाफ कॉल सुन सकता है। कभी भी कहें, स्टाफ से बात कराएँ।" if hi else
                 "Staff may listen. Say speak to staff at any time.")
        tone = ((" कर्मचारी के कॉल पर जुड़ने पर आपको एक छोटी बीप सुनाई देगी।" if hi else
                 " A short tone signals that a staff member has joined the call.") if phone else "")
        # The final question gives callers a clear cue to speak.
        return f"{intro} {staff}{tone} {ask}"
    receptionist.monitor_task = asyncio.create_task(receptionist.monitor_transfer(greeting))
    if CONTROL_PUSH:
        receptionist.follow_control(started, lambda: ctx.shutdown("a newer worker has the call"))


if __name__ == "__main__":
    if sys.argv[1:2] != ["download-files"]:  # the image build runs download-files without credentials or models
        if os.environ.get("VOCURA_STARTUP_PROBE") == "1":
            STARTED.unlink(missing_ok=True)
        try:
            speech_router.Settings.read()
            if check_startup() != "local" and os.environ.get("V2S_REMOTE_SERVICES") == "none":
                raise ProviderError("V2S_REMOTE_SERVICES=none needs STT_PROVIDER=local.")
        except ProviderError as error:
            raise SystemExit(str(error)) from error
    agents.cli.run_app(server)
