"""Sarvam speech for a call: one recogniser that hears Hindi and English at once, and one person's voice in both.

The recogniser runs on the live endpoint in Hindi with mixed speech on. Measured with Indian English and Hindi callers,
it writes each in its own script ("My name is Meera Joshi", "मुझे आँखों के doctor से मिलना है"), so a caller can change
language at any moment and nothing has to be switched. Text arrives about half a second after they stop.

The voice is the same speaker in both languages. If the newer voice model is refused, the earlier one takes over, and
if a key runs out of credit the next key does, without dropping the call.
"""
import logging

from livekit.agents import stt, tts
from livekit.plugins import sarvam

import sarvam_keys

VOICES = {"en-IN": "ishita_en_customer", "hi-IN": "ishita_enhi_customer"}
EARLIER = "ishita"
SPEECH_RATE = 22050


def hospital_words(names=()):
    """Names the recogniser should expect. Kept short: a long list starts to replace ordinary words."""
    return list(dict.fromkeys(n for n in names if n and len(n) <= 64))[:24]


class Voices:
    """Every configured voice, changed together when the caller changes language."""

    def __init__(self, newer, earlier):
        self.newer, self.earlier = newer, earlier

    def update_options(self, target_language_code):
        for voice in self.newer:
            voice.update_options(target_language_code=target_language_code, speaker=VOICES[target_language_code])
        for voice in self.earlier:
            voice.update_options(target_language_code=target_language_code)


class BothLanguages:
    """The recogniser needs no change; the worker only has to know that switching is possible."""

    def set_language(self, code):
        pass


def speech(language, names=(), keys=None):
    """(recogniser, speech, voices) for one call."""
    keys = sarvam_keys.in_order(keys or sarvam_keys.configured())
    listeners = [sarvam.STTRealtime(language="hi-IN", mode="codemix", model="saaras:v4", stream_type="fast", api_key=key,
                                    keyterms=hospital_words(names), vad_min_silence_ms=300) for key in keys]
    newer = [sarvam.TTS(target_language_code=language, model="bulbul:v4-flash", speaker=VOICES[language], api_key=key,
                        speech_sample_rate=SPEECH_RATE) for key in keys]
    earlier = [sarvam.TTS(target_language_code=language, model="bulbul:v3", speaker=EARLIER, api_key=key,
                          speech_sample_rate=SPEECH_RATE) for key in keys]
    owner = {id(part): key for parts in (listeners, newer, earlier) for part, key in zip(parts, keys)}

    def noted(event, part):
        # Only the recogniser and the earlier voice say something about the key itself: the newer voice can be refused
        # on an account that is otherwise in credit.
        if id(part) in owner and part not in newer:
            sarvam_keys.note(owner[id(part)], event.available)
        elif not event.available:
            logging.warning("The newer voice is not available on one key")

    recogniser = listeners[0]
    if len(listeners) > 1:
        recogniser = stt.FallbackAdapter(listeners)
        recogniser.on("stt_availability_changed", lambda event: noted(event, event.stt))
    voice = tts.FallbackAdapter([*newer, *earlier])
    voice.on("tts_availability_changed", lambda event: noted(event, event.tts))
    return recogniser, voice, Voices(newer, earlier)
