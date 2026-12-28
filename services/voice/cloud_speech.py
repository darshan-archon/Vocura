"""Sarvam speech for a call: one recogniser that hears Hindi and English at once, and one person's voice in both.

The recogniser runs on the live endpoint in Hindi with mixed speech on. Measured with Indian English and Hindi callers,
it writes each in its own script ("My name is Meera Joshi", "मुझे आँखों के doctor से मिलना है"), so a caller can change
language at any moment and nothing has to be switched. Text arrives about half a second after they stop.

The voice is the same speaker in both languages. If the newer voice model is refused, the earlier one takes over, and
if a key runs out of credit the next key does, without dropping the call.
"""
import logging
import re

from livekit.agents import stt, tts
from livekit.plugins import sarvam

import sarvam_keys
import spare_voice

VOICES = {"en-IN": "ishita_en_customer", "hi-IN": "ishita_enhi_customer"}
EARLIER = "ishita"
SPEECH_RATE = 22050


def hospital_words(names=()):
    """Names the recogniser should expect. Kept short: a long list starts to replace ordinary words."""
    # Generic locations can override unrelated commands (repeat -> parking).
    # Keep both verbs together so that promoting reschedule does not
    # systematically turn new bookings into changes.
    terms = ("schedule","reschedule","repeat",*names)
    return list(dict.fromkeys(n for n in terms if n and len(n) <= 64))[:24]


RUN = re.compile(r"(?:(?:and|or|और|या)\s+)?(?:(?:dr|doctor|डॉ|डॉक्टर)\.?\s*)?", re.I)


def without_hints(text, names):
    """The recogniser sometimes writes down the list of names it was given in place of what was said: "By the way,
    Dr Anil Rao, Dr Farah Qureshi, Dr Kavita Iyer ...". Nobody says three full names in a row: that part is taken out."""
    known = "|".join(sorted({re.escape(re.sub(r"^(?:dr|doctor)\.?\s+", "", n, flags=re.I)) for n in names if n}, key=len, reverse=True))
    if not known:
        return text
    one = RUN.pattern + f"(?:{known})"
    rest, found = re.subn(rf"{one}(?:[\s,.;]+{one}){{2,}}[\s,.;]*", " ", text, flags=re.I)
    return " ".join(rest.split()) if found else text


class Voices:
    """Every configured voice, changed together when the caller changes language."""

    def __init__(self, newer, earlier, spare):
        self.newer, self.earlier, self.spare = newer, earlier, spare

    def update_options(self, target_language_code):
        for voice in self.newer:
            voice.update_options(target_language_code=target_language_code, speaker=VOICES[target_language_code])
        for voice in self.earlier:
            voice.update_options(target_language_code=target_language_code)
        self.spare.update_options(target_language_code)


class BothLanguages:
    """Hears Hindi and English at once, so a language change needs nothing. A name does.

    In Hindi mode "Charan" came back as शरण ("refuge") or चरण ("feet") in three of four recordings: with no sentence
    around it, a name is taken for the nearest Hindi word. In English mode the same recordings were all right, and
    "मेरा नाम चरण रेड्डी है" arrives as "Mera naam Charan Reddy hai", which is how the hospital's records spell it.
    So the recogniser listens in English mode while the question is a name, and only then: ordinary Hindi stays in its
    own script. The family's names are NOT given to it as hints. That turned Sharan and Chetan into Charan, which is
    the wrong patient.
    """

    def __init__(self, listeners=(), directory=()):
        self.listeners, self.names = listeners, False
        self.directory=tuple(directory)
        self.prompt=False

    def directory_prompt(self, active):
        # Doctor names can displace unrelated words in open conversation.
        # Only give ASR the published roster during an actual choice.
        active=bool(active and self.directory and not self.names)
        if active!=self.prompt:
            for listener in self.listeners:
                listener.update_options(keyterms=hospital_words(self.directory) if active else None)
            self.prompt=active

    def set_language(self, code):
        pass

    def hear_names(self, asked):
        if asked != self.names:
            self.names = asked
            for listener in self.listeners:
                listener.update_options(language="en-IN" if asked else "hi-IN")


def speech(language, names=(), keys=None):
    """(recogniser, speech, voices, ears) for one call."""
    keys = sarvam_keys.in_order(keys or sarvam_keys.configured())
    ready = sarvam_keys.rested(keys)
    listeners = [sarvam.STTRealtime(language="hi-IN", mode="codemix", model="saaras:v4", stream_type="fast", api_key=key,
                                    keyterms=None, vad_min_silence_ms=300) for key in keys]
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

    # Even with one listener, publish availability transitions. A raw STT
    # instance doesn't emit the fallback adapter's exhaustion signal.
    recogniser = stt.FallbackAdapter(listeners)
    recogniser.on("stt_availability_changed", lambda event: noted(event, event.stt))
    # No second try with the same key: the next one is tried at once. The last voice is a recording that needs no network.
    spare = spare_voice.SpareVoice(language)
    # Both voices of the keys that work come before any voice of a key that has just failed: otherwise one slow moment on
    # a good key means waiting for every used-up key to refuse first.
    cloud = [part for good in (True, False) for voices in (newer, earlier) for part in voices if (owner[id(part)] in ready) is good]
    voice = tts.FallbackAdapter([*cloud, spare], max_retry_per_tts=0)

    def spent(part):
        key = owner[id(part)]
        sarvam_keys.note(key, False)
        return [other for other in cloud if owner[id(other)] == key]

    voice.line = spare_voice.Line(voice, cloud, spent)
    voice.on("tts_availability_changed", lambda event: noted(event, event.tts))
    return recogniser, voice, Voices(newer, earlier, spare), BothLanguages(listeners,names)
