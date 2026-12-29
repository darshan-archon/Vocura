import asyncio
from functools import lru_cache
import hashlib
import wave
from contextlib import nullcontext
import logging
import os
import re
import sys
import time
from uuid import uuid4
from pathlib import Path

import httpx
from livekit import agents, api, rtc
from livekit.agents import Agent, AgentSession, APIConnectOptions, StopResponse, llm, room_io, stt, tts
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import sarvam, silero

import pauses
from cloud_speech import without_hints
import sarvam_keys
import spare_voice
from media_trace import MediaTrace
from room_roles import room_role
from outcome import FALLBACK, deliver_turn, read_late
from providers import ProviderError, check_startup

# Loading the trust store on the audio loop can stall takeover callbacks.
# Share only TLS configuration. Each request still has its own client.
SERVICE_TLS = httpx.create_ssl_context()
CATCH_UP_SECONDS = 2.0  # how long this turn waits for older words to be read first (Receptionist.catch_up)
# A 430 ms gap split a natural mid-phrase hesitation into two unrelated
# transcripts. Keep the 1.1 s final turn boundary and separate digit pause.
SPEECH_PAUSE = 0.52
DIGIT_PAUSE = 1.6
HOLD_AFTER = 2.6  # A person says something when they need longer than this. Never on two turns in a row.
WORDLESS_AFTER = 1.5   # seconds after a sound ends by which any words in it have been written down (usually half a second)
OWED_AFTER = 2.5  # Speech recognition has answered by then if the sound was words.
HEARD_AFTER = 2.0  # An answer cut off sooner than this has not been heard.
REPEAT = ("Sorry, I didn't catch that. Could you say it again?", "माफ़ कीजिए, मैं समझ नहीं पाई। एक बार फिर बोलिए।")
# No recogniser answers (out of reach, or every key out of credit): the page says so too (useOrbState.ts).
CANNOT_HEAR = ("I can't hear you at the moment. Please type to me on this page, or press Get a person. In an emergency, call 112.",
               "मैं अभी आपको सुन नहीं पा रही हूँ। कृपया इसी पेज पर लिखें, या “किसी व्यक्ति को बुलाएँ” दबाएँ। आपात स्थिति हो तो 112 पर कॉल करें।")
LINE_DROPPED = ("Sorry, the line dropped for a moment. Could you say that again?",
                "माफ़ कीजिए, लाइन एक पल के लिए कट गई थी। एक बार फिर बोलिए।")
OPENERS = frozenset("by the way so um uh oh ok okay and well hi hello hey actually then तो और अच्छा नमस्ते हेलो".split())
STILL_AFTER = 9.0
STILL = ("I'm still here, this is taking a little longer than usual.", "मैं यहीं हूँ, इसमें थोड़ा ज़्यादा समय लग रहा है।")
HOLD = (("One moment.", "Just a second, please.", "Bear with me."), ("एक पल।", "बस एक सेकंड।", "ज़रा रुकिए।"))

def without_words(record):
    """The speech library adds what a caller said to some of its own warnings. It must never reach a log."""
    for name in [name for name in vars(record) if name.startswith("lk.pii")]:
        delattr(record, name)
    return True


logging.getLogger("livekit.agents").addFilter(without_words)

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
        import decode_ahead  # avoid blocking the audio event loop during job dispatch
        from local_speech import load_models
        # LiveKit replenishes idle processes even while active rooms are decoding.
        # Keep both languages ready, with fewer CPU threads per concurrent caller.
        threads = int(os.getenv("VOCURA_DECODER_THREADS") or ("2" if idle_processes > 1 else "4"))
        if not 1 <= threads <= 64:
            raise ValueError("Invalid VOCURA_DECODER_THREADS")
        proc.userdata["local_models"] = load_models(cpu_threads=threads)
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


async def speech_providers(provider, language, models=None, names=()):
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
    if os.getenv("VOCURA_CLOUD_SPEECH", "live") == "live":
        import cloud_speech
        recognizer, speech, voices, ears = cloud_speech.speech(language, names)
        speech.voices, speech.ears = voices, ears   # the worker changes the voice's language, and listens for names, here
        return recognizer, speech
    return sarvam_speech(language)


def sarvam_speech(language, keys=None):
    """The earlier set-up (VOCURA_CLOUD_SPEECH=fixed): one language for the whole call."""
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


async def published_names():
    """Doctor and department names, so the recogniser spells them the way the hospital does. Optional."""
    try:
        async with httpx.AsyncClient(timeout=1, verify=SERVICE_TLS) as client:
            reply = await client.get("http://api:8000/internal/speech-names",
                                     headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]})
            reply.raise_for_status()
            return [str(name) for name in reply.json()["names"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return ()


def with_owed(owed, reply):
    """An answer the caller talked over before it could start, then the answer to what they said since.

    Its closing question is left out, so a "yes" can only mean the last question asked. When the caller simply asked
    again, the new answer already says it."""
    facts = " ".join(s for s in re.split(r"(?<=[.!?।])\s+(?=[^\W\d_a-z])", owed.strip()) if not s.endswith("?"))
    mine, new = (set(re.findall(r"[\w\u0900-\u097f]+", text.lower())) for text in (facts, reply))
    if not mine or len(mine & new) >= 0.7 * len(mine):
        return reply
    return facts + " " + reply


def interrupted_assistant(item):
    # conversation_item_added also carries AgentHandoff and tool records.
    return getattr(item, "role", None) == "assistant" and bool(getattr(item, "interrupted", False))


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


# Said to somebody who waits for staff in silence. Alerting the desk is not contacting an ambulance, so an urgent caller
# whom nobody has answered is told so plainly, again and again. CLINICAL REVIEW NEEDED: the words and the seconds.
NOBODY_YET = {True: ("Nobody has joined the call yet. I am still alerting our staff, but I cannot send an ambulance. If it is an emergency, please call 112 now.",
                     "अभी तक कोई कॉल पर नहीं आया है। मैं स्टाफ को लगातार बुला रही हूँ, पर मैं एम्बुलेंस नहीं भेज सकती। इमरजेंसी हो तो कृपया अभी 112 पर कॉल करें।"),
              False: ("I'm still here. Our staff have not picked up yet, but they can see your request.",
                      "मैं अभी भी यहाँ हूँ। स्टाफ ने अभी कॉल नहीं उठाया है, पर उन्हें आपका अनुरोध दिख रहा है।")}
NOBODY_YET_AFTER = {True: (25, 45), False: (60, 90)}      # quiet seconds before the first time, and before each time after


WARN_ENDING = 75
ENDING = ("We can talk for about one more minute on this call. Tell me what you still need, or ask for a member of staff.",
          "इस कॉल पर हम करीब एक मिनट और बात कर सकते हैं। जो बाकी है वह बताइए, या स्टाफ से बात करने को कहिए।")
ENDED = ("Our time on this call is over. Please call again if you need anything else. In an emergency, call 112. Goodbye.",
         "इस कॉल का समय पूरा हो गया है। कुछ और चाहिए तो फिर से कॉल कीजिए। आपातकाल हो तो 112 पर कॉल करें। नमस्ते।")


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
        self.transfer_phase = None
        self.media_paused = False
        self.takeovers = 0
        self.checked_in = False
        self.blank_timer = None
        self.audio_monitor = None
        self.audio_pending = False
        self.checks = set()
        self.sound_at = time.monotonic()        # when the caller or we last made a sound
        self.told_waiting = 0
        self.overlap = None
        self.turn_count = 0
        self.speech_epoch = 0
        self.recognizers, self.unheard, self.deaf = 0, set(), False
        self.hearing_revision = 0
        self.holds = 0
        self.waiting_line = None
        self.last_hold = -1
        self.last_reply = None
        self.unheard_question = False
        self.quiet_at = None
        self.delivering = set()
        self.playouts = {}
        self.render_baselines = {}
        self.overlapped_playout = False
        self.onset_turn = self.onset_at = self.ended_at = None
        self.phone_call = False
        self.owed = None        # (turn id, answer, hindi): public information nobody has heard yet
        self.owed_timer = None
        self.repaying = {}      # speech handle -> [the owed answer it carries, when it started]
        self.receipts = set()
        self.review_task = None
        self.trace = MediaTrace()
        self.recognizer = self.speaker = None
        self.language_revision = 0
        self.awaiting_digits = False
        self.conversational = False
        self.transfer_known = False
        self.private = False
        self.mixed_opening = True
        self.live_words = False     # the recogniser sends the caller's words before their turn is over
        self.heard = []
        self.field = None
        self.hints = ()         # the names the recogniser was told to expect
        self.quiet = None
        self.thinking = set()
        self.turn_http = None
        self.unread = []        # turns the API never answered: still to be read for danger
        self.reading_late = asyncio.Lock()
        self.told_ending = False
        self.claimed, self.epoch = False, None      # the API's number for this worker, sent with every turn
        self.reply_turn, self.playback = None, {}   # the turn last answered, and what became of each answer

    def set_language(self, code):
        if self.recognizer is None or code not in ("hi-IN", "en-IN"):
            return
        if self.hindi != (code == "hi-IN"):
            self.recognizer.set_language(code)
            self.speaker.update_options(target_language_code=code)
            self.hindi = code == "hi-IN"
            self.language_revision += 1

    def expect_name(self, data):
        """The question just asked wants a person's name: let the recogniser spell it as a name (cloud_speech)."""
        hear = getattr(self.recognizer, "hear_names", None)
        if hear:
            hear(data.get("asks_name") is True)
        directory=getattr(self.recognizer,"directory_prompt",None)
        if directory:
            directory(data.get("directory_prompt") is True and not data.get("awaiting_digits")
                      and not data.get("triage") and not data.get("phase"))

    def apply_privacy(self, data):
        self.expect_name(data)
        self.private = data.get("cloudAllowed") is not True
        digits = data.get("awaiting_digits")
        self.field = data.get("field")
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
        collecting = digits and not conversational
        if self.live_words:
            return                  # words_heard() waits according to what was said, not to what was asked
        self.pause_detector.update_options(
            min_silence_duration=DIGIT_PAUSE if collecting else SPEECH_PAUSE)

    def words_heard(self, event):
        """A finished piece of speech, usually half a second before the turn ends: decide how long to wait for more, and
        let the server start on the answer meanwhile. The turn itself is still sent, checked and saved as always."""
        if not event.is_final or not (event.transcript or "").strip() or self.human_in_control():
            return
        self.heard.append(event.transcript.strip())
        text = " ".join(self.heard)
        delay = pauses.quiet_after(text, self.field if self.awaiting_digits and not self.conversational else None)
        self.wait_quietly(delay)
        # These partials are still delivered in full through /internal/turn.
        # Avoid competing with live calls for an immediately stale rehearsal.
        if delay in (pauses.LONG, pauses.DIGITS) or (self.awaiting_digits and not self.conversational):
            return
        if (self.transfer_phase is None and self.transfer_known and not self.audio_pending
                and len(pauses.digits(text)) < 3 and len(text.split()) > 1):
            task = asyncio.create_task(self.think(text))
            self.thinking.add(task)
            task.add_done_callback(self.thinking.discard)

    def wait_quietly(self, seconds):
        if seconds != self.quiet:
            self.quiet = seconds
            self.session.update_options(endpointing_opts={"min_delay": seconds, "max_delay": max(3.0, seconds)})

    def turn_transport(self):
        # One pool per LiveKit job. Standalone agents have no job lifetime.
        if self.turn_http is not None:
            return nullcontext(self.turn_http)
        return httpx.AsyncClient(timeout=15, verify=SERVICE_TLS)

    async def think(self, text):
        try:
            async with self.turn_transport() as client:
                await client.post("http://api:8000/internal/think", timeout=1.5, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                                  json={"call_id": self.room.name, "turn_id": str(uuid4()), "text": text, "bilingual": True})
        except httpx.HTTPError:
            pass    # only a head start; the turn itself does not depend on it

    async def authorize_audio(self):
        """Check immediately before each hybrid upload, including key failover."""
        if not self.cloud_allowed():
            return False
        try:
            async with self.turn_transport() as client:
                response = await client.get(f"http://api:8000/internal/calls/{self.room.name}/transfer",timeout=0.8,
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
        return (self.transfer_phase is None and not self.human_in_control()
                and self.session.agent_state == "listening")

    async def audio_check(self, cue, publication):
        if self.audio_pending:
            return
        try:
            await self._audio_check(cue, publication)
        finally:
            self.audio_pending = False

    def faint_voice(self):
        """Somebody is speaking too softly to stand out from the talk around them (background.py): ask, and if nobody
        answers, staff are called. It says nothing about urgency."""
        microphone = next((pub for person in self.room.remote_participants.values() if not person.identity.startswith("staff-")
                           for pub in person.track_publications.values() if pub.source == rtc.TrackSource.SOURCE_MICROPHONE), None)
        if microphone and not microphone.muted and self.can_listen() and self.session.user_state != "speaking":
            task = asyncio.get_running_loop().create_task(self.audio_check("fading_speech", microphone))
            self.checks.add(task)
            task.add_done_callback(self.checks.discard)

    async def _audio_check(self, cue, publication):
        # The API also checks typed replies, call state, elapsed time and prior actions.
        url = f"http://api:8000/internal/calls/{self.room.name}/audio-check"
        headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
        count = self.turn_count
        takeovers = self.takeovers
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
                if (outcome["action"] != "ask" or takeovers != self.takeovers or count != self.turn_count
                        or publication.muted or not self.can_listen()):
                    return
                self.checked_in = True
                self.audio_pending = True
                words = ("क्या आप मुझे सुन पा रहे हैं? कृपया जवाब दें। जवाब नहीं मिला तो मैं स्टाफ को बुलाऊँगी।"
                         if self.hindi else "Can you hear me? Please respond. If I don't hear back, I'll ask staff to help.")
                handle = self.session.say(words, allow_interruptions=True, add_to_chat_ctx=False)
                await handle.wait_for_playout()
                await asyncio.sleep(12)
                if takeovers != self.takeovers or count != self.turn_count or publication.muted or not self.can_listen():
                    return
                # VAD alone can be background talk, coughing or an unfinished
                # utterance. Give the transcript time to arrive, but never let
                # an open microphone silently dismiss an unanswered check.
                if self.session.user_state == "speaking":
                    await asyncio.sleep(8)
                    if takeovers != self.takeovers or count != self.turn_count or publication.muted or not self.can_listen():
                        return
                outcome = await post({"cue": cue, "check_id": outcome["check_id"]})
                if outcome["action"] == "review" and takeovers == self.takeovers and not self.human_in_control():
                    self.session.say("मैंने स्टाफ को मदद के लिए बुलाया है।" if self.hindi else
                                     "I have asked staff to help. Please stay on the call.")
        except (httpx.HTTPError, ValueError):
            logging.warning("Audio check could not be confirmed by the API")
            if (self.audio_pending and count == self.turn_count and takeovers == self.takeovers
                    and not publication.muted and self.can_listen() and self.session.user_state != "speaking"):
                self.session.say(FALLBACK[self.hindi], allow_interruptions=True, add_to_chat_ctx=False)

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
                self.checked_in = True
                text = ("मुझे साफ़ सुनाई नहीं दिया। फिर से बोलिए या स्टाफ कहें।" if self.hindi else
                        "I couldn't hear that clearly. Please repeat it or say staff.")
                self.session.say(text, allow_interruptions=True, add_to_chat_ctx=False)

        def schedule():
            if current() and not self.blank_timer:
                self.blank_timer = asyncio.get_running_loop().call_later(1.2, repeat)

        return schedule

    def stop_waiting_line(self, number=None):
        """Release only this turn's filler. Never interrupt the session, an
        identity prompt, an urgent response, or staff audio to clear the queue."""
        line = self.waiting_line
        if line is None or number is not None and line[0] != number:
            return
        self.waiting_line = None
        try:
            line[1].interrupt()  # LiveKit is idempotent for completed handles.
        except RuntimeError:
            logging.warning("Wait announcement no longer interruptible")

    def check_in(self, event, phone=False):
        self.trace.vad(event.new_state == "speaking")
        self.sound_at = time.monotonic()
        if event.new_state == "speaking":
            self.stop_waiting_line()
            # A cough or our own voice in their speaker, long enough ago for its words to have come if it had any, is not
            # part of what they start to say now: without this, one such sound made the next clear "yes" count as cutting in.
            if not self.heard and self.quiet_at is not None and self.sound_at - self.quiet_at >= WORDLESS_AFTER:
                self.overlapped_playout = False
            self.quiet_at = None
            # Remember the start, even if a short yes finalizes after the last syllable.
            self.overlapped_playout |= bool(self.playouts or self.delivering)
            self.onset_turn = self.reply_turn
            self.onset_at = self.sound_at
            self.speech_epoch += 1
            if self.owed_timer:
                self.owed_timer.cancel()
            if self.blank_timer:
                self.blank_timer.cancel()
                self.blank_timer = None
            return
        if self.quiet_at is None:
            self.quiet_at = self.sound_at
        self.pay_owed_soon()
        # One gentle prompt per quiet stretch. Silence alone never determines urgency.
        if (event.new_state != "away" or self.checked_in or self.transfer_phase is not None
                or self.human_in_control() or self.session.agent_state != "listening"):
            return
        self.checked_in = True
        if self.deaf:
            words = self.hearing_notice()
        elif self.hindi:
            words = "मैं लाइन पर हूँ। स्टाफ से बात करने के लिए स्टाफ कहें।"
            if not phone:
                words += " आप यहाँ लिख भी सकते हैं।"
        else:
            words = "I am still here. Say staff to ask for a person."
            if not phone:
                words += " You can also type on this call."
        self.session.say(words,allow_interruptions=True,add_to_chat_ctx=False)

    def pay_owed_soon(self):
        """The sound that held an answer back may have been a cough. If no words follow it, say the answer after all."""
        if self.owed_timer:
            self.owed_timer.cancel()
        if self.owed is None or self.session.user_state == "speaking":
            return
        epoch, number = self.speech_epoch, self.turn_count
        def pay():
            if (self.owed is None or self.human_in_control() or (epoch, number) != (self.speech_epoch, self.turn_count)
                    or self.session.user_state == "speaking"):
                return
            owed, self.owed = self.owed, None
            turn_id, reply, _ = owed
            self.unheard_question = False
            self.say_tracked(reply, turn_id)
            self.reply_turn = turn_id
            self.playback.pop(turn_id, None)
            self.repaying[self.last_reply] = [owed, None]
            self.last_reply.add_done_callback(self.played)
        self.owed_timer = asyncio.get_running_loop().call_later(OWED_AFTER, pay)

    def takeover_mic(self):
        return any(room_role(person.identity,self.room.name) == "takeover" and
                   any(pub.source == rtc.TrackSource.SOURCE_MICROPHONE and not pub.muted
                       for pub in person.track_publications.values())
                   for person in self.room.remote_participants.values())

    def suspend_reception(self):
        if not self.media_paused:
            self.media_paused = True
            self.takeovers += 1
            self.owed = None
            self.session.input.set_audio_enabled(False)
            self.session.interrupt(force=True)

    def sync_media(self,*_):
        if self.takeover_mic():
            self.suspend_reception()

    def announce_observer(self,person):
        mode = room_role(person.identity,self.room.name)
        if mode in ("listen","join") and not self.takeover_mic():
            if mode == "listen":
                self.session.say("स्टाफ का एक सदस्य अब कॉल सुन रहा है।" if self.hindi else "A staff member is now listening.")
            else:
                self.session.say("स्टाफ का एक सदस्य बातचीत में शामिल हुआ है।" if self.hindi else "A staff member has joined the conversation.")

    async def monitor_transfer(self,greeting):
        """greeting(first_time, welcome) builds the opening line from what the API knows about this caller."""
        last = None
        first_status = True
        unavailable = False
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
                await self.claim(client)
                try:
                    revision = self.language_revision
                    response = await client.get(url, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]})
                    response.raise_for_status()
                    data = response.json()
                    state = validated_transfer(data)
                except (httpx.HTTPError, ValueError):
                    self.transfer_known = False
                    if not unavailable:
                        logging.warning("Transfer state unavailable. Keeping previous media controls.")
                    unavailable = True
                    await asyncio.sleep(2)
                    continue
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
                if first_status and not resuming:
                    # A replacement worker may start in the middle of a human or urgent call.
                    if state is None and not self.human_in_control():
                        self.unheard_question = data.get("reviewFirst") is True
                        self.last_reply = self.session.say(
                            greeting(data.get("firstTime"), data.get("welcome")), allow_interruptions=True)
                    elif data.get("welcome") and not self.human_in_control():
                        # Staff were asked for as the call opened (said it was urgent while waiting in line, or called
                        # back after hanging up while waiting for staff): say so, with the disclosure.
                        self.session.say(greeting(False, data["welcome"]), allow_interruptions=False)
                first_status = False
                # An urgent request starts open to every desk; the reply already told the caller staff are coming.
                opening = state == "Waiting for staff" and last in (None, "Queued")
                if state != last and state in messages and not opening and not self.takeover_mic():
                    self.session.say(messages[state][int(self.hindi)])
                last = state
                self.still_waiting(data)
                if self.unread and not self.delivering:
                    await self.catch_up(client)
                await self.time_left(data.get("secondsLeft"))
                await asyncio.sleep(2)

    async def claim(self, client):
        """Tell the API that this worker speaks for the call now. A worker it replaced can no longer book or answer."""
        if self.claimed:
            return
        try:
            response = await client.post(f"http://api:8000/internal/calls/{self.room.name}/owner",
                                         headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]})
            if response.status_code != 404:
                response.raise_for_status()
                epoch = response.json().get("epoch")
                self.epoch = epoch if type(epoch) is int else None
            self.claimed = True
        except (httpx.HTTPError, ValueError, AttributeError):
            if self.claimed is False:       # once, not every two seconds
                logging.info("The call is not claimed yet")
            self.claimed = None

    async def catch_up_alone(self):
        """With a connection of its own: it may go on after the turn that started it."""
        try:
            async with httpx.AsyncClient(timeout=15, verify=SERVICE_TLS) as client:
                await self.catch_up(client)
        except httpx.HTTPError:
            pass                        # still unread, and tried again (outcome.read_late)

    async def catch_up(self, client):
        """The API is back. What the caller said while it was away may have been an emergency."""
        async with self.reading_late:
            urgent = await read_late(client, self.unread, {"X-Service-Token": os.environ["SERVICE_TOKEN"]})
        if urgent and not self.human_in_control():
            self.session.say(urgent, allow_interruptions=True)

    async def time_left(self, seconds):
        """Fifteen minutes is the limit for talking to a machine. The API says how much is left, and says nothing while
        staff are wanted or on the line: then the call is not ended. The caller is told before it is."""
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or self.human_in_control():
            return
        if seconds > WARN_ENDING:
            self.told_ending = False
        elif not self.told_ending and self.session.agent_state != "speaking" and self.session.user_state != "speaking":
            self.told_ending = True
            self.session.say(ENDING[int(self.hindi)], allow_interruptions=True, add_to_chat_ctx=False)
        elif seconds <= 0 and self.told_ending and not self.delivering:
            await self.end_call()

    async def end_call(self):
        async with asyncio.timeout(10):
            await self.session.say(ENDED[int(self.hindi)], allow_interruptions=False, add_to_chat_ctx=False)
        await self.close_room()

    def update_transfer(self,phase):
        self.transfer_phase = phase
        if phase in ("checking_audio", "connected", "connection_lost", "resolved"):
            self.suspend_reception()
        if phase is None and not self.takeover_mic():
            if self.media_paused:
                self.session.input.set_audio_enabled(True)
                self.session.say("इंतज़ार के लिए धन्यवाद, मैं फिर से आपके साथ हूँ।" if self.hindi else "Thank you for waiting. I'm back with you.")
            self.media_paused = False

    def receipt(self, turn_id, phase):
        # Never hold audio or the next patient turn waiting for telemetry.
        media = self.trace.receipt(turn_id, phase)
        owner = self.epoch
        async def send():
            payload={"turn_id":turn_id,"phase":phase}
            if owner is not None:
                payload["owner_epoch"]=owner
            if media:
                payload["media"]=media
            # Only retry idempotent terminal receipts, never the caller's
            # turn. A replacement owner must not act on an old response.
            for attempt in range(2):
                try:
                    async with self.turn_transport() as client:
                        reply=await client.post(f"http://api:8000/internal/calls/{self.room.name}/playback",
                            timeout=2, headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},json=payload)
                        reply.raise_for_status()
                except httpx.HTTPError as exc:
                    transient=isinstance(exc,httpx.TransportError) or (
                        isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code in (502,503,504))
                    if attempt or not transient or phase!="completed" or self.epoch!=owner:
                        logging.warning("Playback receipt unavailable")
                        return
                    await asyncio.sleep(.15)
                    if self.epoch!=owner:
                        return
                    continue
                if phase=="completed" and self.epoch==owner and reply.json().get("ended") is True:
                    await self.close_room()
                return
        task = asyncio.create_task(send())
        self.receipts.add(task)
        task.add_done_callback(self.receipts.discard)

    def still_waiting(self, data):
        """Staff were asked for and nobody has answered: say so, however quiet the caller is."""
        if data["phase"] not in ("requested", "fallback") or self.takeover_mic():
            self.told_waiting = 0
            return
        urgent = data.get("urgentRecorded") is True
        if (time.monotonic() - self.sound_at < NOBODY_YET_AFTER[urgent][bool(self.told_waiting)]
                or self.session.agent_state != "listening" or self.session.user_state == "speaking"):
            return
        self.told_waiting += 1
        self.sound_at = time.monotonic()
        self.session.say(NOBODY_YET[urgent][int(self.hindi)], allow_interruptions=True, add_to_chat_ctx=False)

    def playback_state(self, event):
        self.sound_at = time.monotonic()
        if event.new_state == "speaking":
            handle = self.session.current_speech
            if handle in self.repaying:
                self.repaying[handle][1] = time.monotonic()
            if handle in self.playouts:
                turn_id, _ = self.playouts[handle]
                self.playouts[handle] = (turn_id, True)
                self.receipt(turn_id, "started")

    def substitutions(self):
        # Any substitution during the handle, even just one sentence, invalidates it.
        return getattr(getattr(self.speaker, "spare", None), "substitutions", 0)

    def say_tracked(self, reply, turn_id):
        baseline = self.substitutions()
        audio = closing_audio(reply, self.hindi)
        # Keep the ordinary speech handle, transcript, interruption rules
        # and completed-playback receipt. Only synthesis is replaced.
        self.last_reply = self.session.say(reply, allow_interruptions=True,
                                           **({"audio":audio} if audio is not None else {}))
        self.playouts[self.last_reply] = (turn_id, False)
        self.render_baselines[self.last_reply] = baseline

    def played(self, handle):
        if handle not in self.playouts:
            return  # repeated completion callback
        turn_id, started = self.playouts.pop(handle)
        if turn_id == self.reply_turn:
            self.ended_at = time.monotonic()
        substituted = self.render_baselines.pop(handle, 0) != self.substitutions()
        self.playback[turn_id] = ("interrupted" if handle.interrupted else "substituted" if substituted
                                  else "completed" if started else "suppressed")
        owed, began = self.repaying.pop(handle, (None, None))
        if (owed and handle.interrupted and self.owed is None and not self.human_in_control()
                and (began is None or time.monotonic() - began < HEARD_AFTER)):
            self.owed = owed        # cut off as it began ("okay ... and where is the pharmacy?"): still not heard
            self.pay_owed_soon()
        if handle.interrupted or substituted or started:
            self.receipt(turn_id, self.playback[turn_id])

    async def report_overlap(self, turn_id, tracks):
        url = f"http://api:8000/internal/calls/{self.room.name}/overlap-check"
        async with httpx.AsyncClient(timeout=2, verify=SERVICE_TLS) as client:
            result = await client.post(url, headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                                       json={"turn_id":turn_id, "tracks":tracks})
            result.raise_for_status()

    def hearing_notice(self):
        if self.phone_call:
            return ("मैं अभी आपको सुन नहीं पा रही हूँ।" if self.hindi else "I can't hear you at the moment.")
        return CANNOT_HEAR[int(self.hindi)]

    async def phone_review(self, revision):
        # One task per outage. Ownership may arrive after the first warning.
        # The server fences each attempt and admits at most one handoff.
        delay = 2
        while True:
            await asyncio.sleep(delay)
            delay = min(15, delay * 2)
            if (not self.deaf or self.hearing_revision != revision
                    or self.transfer_phase is not None or self.human_in_control()):
                return
            if not self.epoch:
                continue
            try:
                async with httpx.AsyncClient(timeout=2, verify=SERVICE_TLS) as client:
                    response = await client.post(f"http://api:8000/internal/calls/{self.room.name}/speech-loss",
                        headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},json={"owner_epoch":self.epoch})
                    response.raise_for_status()
                    if response.json().get("requested"):
                        return
            except (httpx.HTTPError, ValueError, AttributeError):
                logging.warning("Phone speech loss could not be reported")

    def hearing(self, event):
        """Is any recogniser left? The caller's page shows it, so that nobody talks to a line that cannot hear them."""
        (self.unheard.discard if event.available else self.unheard.add)(id(event.stt))
        deaf = 0 < self.recognizers <= len(self.unheard)
        if deaf == self.deaf:
            return
        self.deaf = deaf
        self.hearing_revision += 1
        if self.review_task:
            self.review_task.cancel()
            self.review_task = None
        logging.log(logging.ERROR if deaf else logging.INFO, "No recogniser can be used" if deaf else "Hearing again")
        task = asyncio.create_task(self.room.local_participant.set_attributes({"vocura.hearing": "lost" if deaf else "ok"}))
        self.thinking.add(task)
        task.add_done_callback(self.thinking.discard)
        if deaf and self.transfer_phase is None and not self.human_in_control():
            if self.phone_call:
                self.review_task = review = asyncio.create_task(self.phone_review(self.hearing_revision))
                self.receipts.add(review)
                review.add_done_callback(self.receipts.discard)
            self.session.say(self.hearing_notice(), allow_interruptions=True, add_to_chat_ctx=False)

    def hearing_lost(self, event):
        """The connection to the recogniser dropped and the next one is taking over. Whatever was said meanwhile is gone,
        so a caller who was being listened to is asked for it again instead of waiting for an answer that never comes."""
        if event.available or self.deaf or not (self.turn_count or self.speech_epoch) or not self.can_listen() or self.delivering:
            return
        number, spoken = self.turn_count, self.speech_epoch
        def ask():
            if (number, spoken) == (self.turn_count, self.speech_epoch) and not self.deaf and self.can_listen() and not self.delivering:
                self.session.say(LINE_DROPPED[int(self.hindi)], allow_interruptions=True)
        asyncio.get_running_loop().call_later(1, ask)

    async def shutdown(self):
        self.transfer_known = False
        if self.blank_timer:
            self.blank_timer.cancel()
            self.blank_timer = None
        if self.overlap:
            await self.overlap.close()
        if self.audio_monitor:
            await self.audio_monitor.close()
        if self.review_task:
            self.review_task.cancel()
        if self.receipts:
            await asyncio.wait(tuple(self.receipts), timeout=0.4)
        if self.monitor_task:
            self.monitor_task.cancel()
            await asyncio.gather(self.monitor_task, return_exceptions=True)

    def human_in_control(self):
        return self.media_paused or self.takeover_mic() or self.transfer_phase in ("checking_audio","connected","connection_lost","resolved")

    def pressed(self, packet, caller):
        """A suggestion the caller pressed on the page. It is their turn, exactly as if they had said it."""
        text = ""
        if packet.topic == "vocura.ask" and packet.participant is not None and packet.participant.identity == caller:
            text = " ".join(packet.data[:600].decode("utf-8", "ignore").split())[:200]
        if not text or self.human_in_control() or not self.transfer_known:
            return
        async def turn():
            try:
                await self.on_user_turn_completed(None, llm.ChatMessage(role="user", content=[text]))
            except StopResponse:
                pass
        self.session.interrupt()
        task = asyncio.create_task(turn())
        self.thinking.add(task)
        task.add_done_callback(self.thinking.discard)

    async def on_user_turn_completed(self, turn_ctx, new_message):
        self.heard.clear()
        self.stop_waiting_line()
        if self.human_in_control():
            raise StopResponse()
        # Local ASR may caption the very sound that started this check. It
        # cannot answer the question, restart the deadline or trip the model.
        if self.audio_pending and COUGH_CAPTION.fullmatch(new_message.text_content or ""):
            raise StopResponse()
        self.checked_in = False
        self.turn_count += 1
        text = new_message.text_content
        if self.hints and (said := without_hints(text or "", self.hints)) != (text or ""):
            if not set(re.findall(r"[^\W\d_]+", said.lower())) - OPENERS:
                self.session.say(REPEAT[int(self.hindi)], allow_interruptions=True)
                raise StopResponse()
            text = said
        spare = getattr(self.speaker, "spare", None)
        if text and isinstance(getattr(spare, "asked", None), float) and time.monotonic() - spare.asked < spare_voice.ECHO:
            text = spare_voice.without_echo(text)       # our own recording, picked up by the caller's phone
            if not text:
                raise StopResponse()
        body = {"call_id": self.room.name, "turn_id": str(uuid4()), "text": text}
        self.trace.begin(body["turn_id"], body["text"] or "", getattr(new_message, "metrics", None))
        if self.recognizer is not None:
            body["bilingual"] = True
            flag=getattr(self.recognizer,"language_repair_text",None)
            if isinstance(flag,str):
                self.recognizer.language_repair_text=None
                if flag==text:
                    body["language_uncertain"]=True
        if self.overlapped_playout or self.delivering or self.unheard_question or (
                self.last_reply is not None and self.last_reply.interrupted is True):
            body["interrupted"] = True
        # A yes counts only for an offer that was heard to its end, so that is said together with it (services/api/control).
        if self.epoch is not None:
            body["owner_epoch"] = self.epoch
        if self.reply_turn:
            body["heard"] = {"turn_id": self.reply_turn, "phase": self.playback.get(self.reply_turn, "started")}
            if self.epoch is not None:
                body["heard"]["after_playout"] = (self.onset_turn == self.reply_turn
                    and self.onset_at is not None and self.ended_at is not None and self.onset_at > self.ended_at
                    and not body.get("interrupted") and body["heard"]["phase"] == "completed")
        self.overlapped_playout = False
        self.onset_turn = self.onset_at = self.ended_at = None
        self.last_reply = None
        self.unheard_question = False
        number = self.turn_count
        headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
        # An old response cannot re-enter a call even after explicit hand-back.
        before = self.takeovers
        epoch = self.speech_epoch

        def interrupted():
            return self.takeovers != before or self.human_in_control()

        pending_offer = False
        discard = interruptible = triage = False
        owed, self.owed = self.owed, None

        conversational = False

        answered = False

        def received(data):
            nonlocal pending_offer, conversational, interruptible, triage, answered, discard
            discard = data.get("discard_on_interrupt") is True
            answered = True
            triage = bool(data.get("triage"))
            interruptible = data.get("interruptible") is True and data.get("triage") is not True
            self.field = data.get("field")
            conversational = data.get("conversational") is True
            pending_offer = data.get("pending_offer") is True and data.get("triage") is not True
            if pending_offer or data.get("triage") or data.get("awaiting_digits"):
                self.mixed_opening = False
            if not interrupted() and number == self.turn_count:
                self.set_language(data.get("language"))
                self.expect_name(data)

        def announce_wait(line):
            self.stop_waiting_line(number)
            handle = self.session.say(line, allow_interruptions=True, add_to_chat_ctx=False)
            if handle is not None:
                self.waiting_line = (number, handle)

        async def hold():
            # Streaming synthesis can finish the real answer while a filler
            # is still buffering, leaving a clipped syllable on the line.
            hold_after = HOLD_AFTER + (1.0 if self.live_words else 0.0)
            await asyncio.sleep(hold_after)
            if (not answered and number > self.last_hold + 1 and number == self.turn_count
                    and not interrupted() and epoch == self.speech_epoch
                    and self.session.user_state != "speaking"):
                words = HOLD[int(self.hindi)]
                line, self.last_hold, self.holds = words[self.holds % len(words)], number, self.holds + 1
                announce_wait(line)
            await asyncio.sleep(STILL_AFTER - hold_after)      # nobody is left in silence until the 20 seconds are over
            if (not answered and number == self.turn_count and not interrupted() and epoch == self.speech_epoch
                    and self.session.user_state != "speaking"):
                announce_wait(STILL[int(self.hindi)])

        # Keep delivery in the caller task so cancellation cannot orphan a retry.
        self.delivering.add(number)
        timer = asyncio.create_task(hold())
        try:
            async with self.turn_transport() as client:
                if self.unread:     # said before this, so read before this, unless that takes too long: they are waiting now
                    self.catching_up = asyncio.create_task(self.catch_up_alone())
                    await asyncio.wait({self.catching_up}, timeout=CATCH_UP_SECONDS)
                reply, digits = await deliver_turn(client, body, headers, self.hindi, interrupted, received)
                if not answered and not interrupted() and body["text"]:
                    self.unread.append(body)
        finally:
            self.delivering.discard(number)
            timer.cancel()
            self.stop_waiting_line(number)
            await asyncio.gather(timer, return_exceptions=True)
        if digits is not None and not interrupted():
            if self.overlap:
                self.overlap.committed(body["text"], body["turn_id"])
            if number == self.turn_count:
                self.listen_for(digits, conversational)
        carried = None
        if reply in FALLBACK and number != self.turn_count and reply and not interrupted():
            # They have said more since, and that is being answered. "I couldn't confirm that" would talk over it.
            self.receipt(body["turn_id"], "suppressed")
            reply = ""
        if reply and not interrupted():
            # The API marks replacement facts as discardable. An older
            # interrupted subject must not be prepended to its correction.
            if owed and not (triage or discard or pending_offer or digits) and owed[2] == self.hindi:
                together = with_owed(owed[1], reply)
                carried, reply = owed if together != reply else None, together
            # The caller can start answering while the server is still
            # preparing a question. Do not read a stale prompt over them or
            # interpret their next "yes" as agreement to an unheard offer.
            # Keep urgent guidance, receipts and uncertain outcomes audible.
            if (digits or pending_offer or interruptible) and (epoch != self.speech_epoch or number != self.turn_count):
                if number == self.turn_count:
                    self.unheard_question = True
                self.receipt(body["turn_id"], "suppressed")
                self.playback[body["turn_id"]] = "suppressed"
                if number != self.turn_count:
                    # A slower request cannot replace the newer receipt or
                    # install an owed timer after the next turn completed.
                    raise StopResponse()
                self.reply_turn = body["turn_id"]
                # Information they asked for is still owed: it goes with the next answer, or on its own if no words
                # follow. A booking question or an offer is not kept; the backend asks it again.
                if interruptible and not discard and not digits and not pending_offer:
                    self.owed = (body["turn_id"], reply, self.hindi)
                    self.pay_owed_soon()
            else:
                self.trace.answer(body["turn_id"], reply)
                if reply in FALLBACK:
                    self.last_reply = self.session.say(reply, allow_interruptions=True)
                else:
                    self.say_tracked(reply, body["turn_id"])
                    self.reply_turn = body["turn_id"]
                    if carried:
                        self.repaying[self.last_reply] = [carried, None]
                    self.last_reply.add_done_callback(self.played)
        raise StopResponse()


# Public fixed lines only. A different server reply (including a carried
# correction) must go through normal synthesis in full.
_CLOSINGS = {
    (False,"You're welcome. Take care, goodbye!"):
        ("en-IN","4ee9481ebcddaaa0e3dc714ba139e24175215f377786dff8d1d4c1b81e23f573"),
    (True,"धन्यवाद। अपना ध्यान रखिए, नमस्ते!"):
        ("hi-IN","b601de6f3c00772e5783d96f0e981ef73b3843d101a7a14aabd2450bdf87555d"),
}


@lru_cache(maxsize=2)
def _closing_pcm(language, digest):
    from io import BytesIO
    try:
        data=(Path(__file__).parent/"lines"/(language+"-goodbye.wav")).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            return None
        with wave.open(BytesIO(data)) as clip:
            if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,22050):
                return None
            return clip.readframes(clip.getnframes())
    except (OSError, EOFError, wave.Error):
        return None


def closing_audio(reply, hindi):
    asset=_CLOSINGS.get((hindi,reply))
    if not asset or not (pcm:=_closing_pcm(*asset)):
        return None

    async def chunks():
        for start in range(0,len(pcm),882):
            data=pcm[start:start+882]
            yield rtc.AudioFrame(data,22050,1,len(data)//2)
    return chunks()


def nearest_voice(on_faint=None):
    """Room options that keep other people's talk out of the call (background.py); VOCURA_NEAREST_VOICE=off leaves it in."""
    if os.environ.get("VOCURA_NEAREST_VOICE", "on") == "off":
        return {}
    from background import NearestVoice
    return {"audio_input": room_io.AudioInputOptions(noise_cancellation=NearestVoice(on_faint))}


def streaming_controls(provider, speech):
    # LocalSpeech.voices is a Piper dictionary, not the cloud controls.
    return provider=="sarvam" and hasattr(speech,"ears") and hasattr(speech,"voices")


@server.rtc_session()
async def entry(ctx: agents.JobContext):
    await ctx.connect()
    patient = await ctx.wait_for_participant(identity="demo-" + ctx.room.name)
    phone = patient.metadata.startswith("phone:")
    language = "hi-IN" if patient.metadata.removeprefix("phone:")=="hi-IN" else "en-IN"
    vad = silero.VAD.load(min_silence_duration=SPEECH_PAUSE)
    provider = check_startup()
    names = await published_names() if provider == "sarvam" else ()
    recognizer, speech = await speech_providers(provider, language, take_models(ctx.proc.userdata, language), names)
    # Keep the SDK's original 1.6 s digit grouping. Only local work
    # can overlap the tail of that silence, never an API or hospital call.
    pipeline = recognizer
    if not recognizer.capabilities.streaming and hasattr(recognizer, "collecting_digits"):
        from decode_ahead import DecodeAhead
        pipeline = stt.StreamAdapter(stt=recognizer, vad=DecodeAhead(vad, recognizer))
    session = AgentSession(
        vad=vad,
        stt=pipeline,
        tts=speech,
        # Local recognition has no partial words. Yield to sustained voice,
        # but still allow a mid-sentence hesitation before closing the turn.
        turn_handling={"turn_detection":"vad", "endpointing":{"min_delay":1.1},
                       "interruption":{"enabled":True, "min_duration":0.32, "min_words":0,
                                       "discard_audio_if_uninterruptible":False}},
        user_away_timeout=18.0,
        # Server warmup drops early microphone frames during the greeting.
        # Browser echo cancellation stays on at capture, including on reconnect.
        aec_warmup_duration=0.0,
        # The voice gets 4 s to connect or to send its next piece of sound, not 10: then the next one is tried.
        # The recogniser keeps the library's own limits: noticing a dead line sooner (3.5 s, not 6) was tried, and it cut
        # connections that would have come back by themselves.
        conn_options=SessionConnectOptions(tts_conn_options=APIConnectOptions(max_retry=1, timeout=4.0)),
    )
    receptionist = Receptionist(ctx.room, language, vad)
    receptionist.phone_call = phone
    if streaming_controls(provider,speech):
        receptionist.recognizer, receptionist.speaker, receptionist.live_words = speech.ears, speech.voices, True
        receptionist.quiet, receptionist.hints = 1.1, names
        session.on("user_input_transcribed", receptionist.words_heard)
        receptionist.recognizers = len(getattr(recognizer, "_stt_instances", ()))
        recognizer.on("stt_availability_changed", receptionist.hearing)
        recognizer.on("stt_availability_changed", receptionist.hearing_lost)
    if hasattr(recognizer, "set_language"):
        receptionist.recognizer, receptionist.speaker = recognizer, speech
        recognizer.on_segment = receptionist.trace.segment
        speech.on_first_pcm = receptionist.trace.first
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
    receptionist.turn_http = httpx.AsyncClient(timeout=15, verify=SERVICE_TLS,
        limits=httpx.Limits(max_connections=8, max_keepalive_connections=3, keepalive_expiry=4))
    ctx.add_shutdown_callback(receptionist.turn_http.aclose)
    session.on("agent_state_changed", receptionist.playback_state)
    session.on("user_state_changed",lambda event: receptionist.check_in(event,phone))
    if phone:
        @session.on("conversation_item_added")
        def clear_interrupted_playback(event):
            if interrupted_assistant(event.item):
                asyncio.create_task(ctx.room.local_participant.publish_data(
                    b"clear",topic="vocura.phone.playback",reliable=True,destination_identities=[patient.identity]))
    await session.start(room=ctx.room, agent=receptionist,
                        room_options=room_io.RoomOptions(participant_identity=patient.identity, **nearest_voice(receptionist.faint_voice)))
    if ctx.proc.userdata.get("classifier") is not None:
        from acoustics import Monitor
        receptionist.audio_monitor = Monitor(ctx.proc.userdata["classifier"], receptionist.can_listen,
                                             receptionist.audio_check)
        receptionist.audio_monitor.start(ctx.room, patient)
    for event in ("track_published","track_unmuted","track_subscribed"):
        ctx.room.on(event,receptionist.sync_media)
    ctx.room.on("participant_connected",receptionist.announce_observer)
    ctx.room.on("data_received", lambda packet: receptionist.pressed(packet, patient.identity))
    # The page offers tapped words only once the listener above is in place, so no tap goes unheard.
    try:
        await ctx.room.local_participant.set_attributes({"vocura.ask": "1"})
    except Exception as exc:
        logging.warning("Tapped words not offered (%s)", type(exc).__name__)
    receptionist.sync_media()
    async def close_room():
        await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))
    receptionist.close_room = close_room
    async def close_at_limit():     # the ordinary limit is time_left; this ends a call whatever else has failed
        await asyncio.sleep(2 * 60 * 60)
        await close_room()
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
        # A caller whose last call dropped mid-request is offered to carry on. The disclosure and
        # the staff line are always said.
        intro = (f"नमस्ते, {hospital} में आपका स्वागत है। मैं यहाँ की वर्चुअल रिसेप्शनिस्ट हूँ।" if hi else
                 f"Hello, I'm {hospital}'s virtual receptionist.")
        ask = welcome or ("बताइए, मैं क्या मदद करूँ?" if hi else "How can I help?")
        staff = ("हमारा स्टाफ यह कॉल सुन सकता है, और आप कभी भी किसी व्यक्ति से बात करने को कह सकते हैं।" if hi else
                 "Staff may listen in, and you can ask for a person any time.")
        if receptionist.audio_monitor and phone:     # on the web this is written beside the call button
            staff += (" मैं ऐसी आवाज़ों पर भी ध्यान देती हूँ जिनसे लगे कि आपको तुरंत मदद चाहिए।" if hi else
                      " I also listen for sounds that you may need urgent help.")
        tone = ((" स्टाफ के जुड़ने पर एक छोटी बीप सुनाई देगी।" if hi else
                 " You'll hear a short tone if someone joins.") if phone else "")
        # The final question gives callers a clear cue to speak.
        return f"{intro} {staff}{tone} {ask}"
    receptionist.monitor_task = asyncio.create_task(receptionist.monitor_transfer(greeting))


if __name__ == "__main__":
    if sys.argv[1:2] != ["download-files"]:  # the image build runs download-files without credentials or models
        if os.environ.get("VOCURA_STARTUP_PROBE") == "1":
            STARTED.unlink(missing_ok=True)
        try:
            check_startup()
        except ProviderError as error:
            raise SystemExit(str(error)) from error
    agents.cli.run_app(server)
