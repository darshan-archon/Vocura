"""Synthetic demo speech with offline decoding and optional hi-IN cloud recognition.

Recognition is final-only: LocalRecognizer decodes a finished utterance (LiveKit's VAD cuts it) and emits one
FINAL_TRANSCRIPT, never INTERIM_TRANSCRIPT (interim_results=False). Interim recognition is a property of the
Sarvam configuration only (see providers.CAPABILITIES). Models are read from SPEECH_MODELS (prepare_models.py).
"""
import asyncio
from copy import copy
import json
import os
import re

import numpy as np
from hinglish import speech_threads
from livekit import rtc
from livekit.agents import stt, tts, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from piper_tts import PiperConfig, PiperVoice

from providers import hindi_model, model_directory


# A clipped syllable between "problem" and "hai" is ambiguous. Never
# infer a missing "nahi" from text, especially for "not breathing".
# Also retry incomplete Hindi "problem" fragments. Never promote a
# single broken word to a symptom without recognizable acoustic evidence.
FRAGMENT = re.compile(r"(?:[^ ]+ ){1,2}प्रॉ(?:ब्लम|बलम|ब्ल|बल|लम|ल)(?: नहीं)?(?: है)?")
POSITIVE = re.compile(r"मुझे (?:ब्रीदिंग|ब्रीडिंग|ब्रिदिंग|ब्रिडिंग|बिदिंग|बीडिंग|बीदिंग)(?: में)? (?:प्रॉब्लम|प्राब्लम) है")
CLIPPED = re.compile(r"मुझे (?:ब्रीदिंग|ब्रीडिंग|ब्रिदिंग|ब्रिडिंग|बिदिंग) (?:प्रॉब्लम|प्राब्लम) (?:म(?:िली?)?|ल) है")
NEGATED = re.compile(r"मुझे (?:ब्रीदिंग|ब्रीडिंग|ब्रिदिंग|ब्रिडिंग|बिदिंग|बीडिंग|बिविंग|बीदिंग) (?:प्रॉब्लम|प्राब्लम) नहीं है")


# Telephone distortion can leave only a few syllables. These strings are
# prompts to check audio, never evidence to synthesize a denial.
MUFFLED = re.compile(
    r"(?:े )?ब(?: ब| बीि)? प्र(?:ॉ(?:ब्लम|बलम)?|ल)(?: है)?|"
    r"(?:मुझे|मुे|मुझसे) (?:ब्रीदिंग|बीडिंग|ब दिन|दिन) प्रॉब्लम (?:ल|लगी है|मिली है)|"
    r"मुझे साफ नहीं आ रही है|मुझे बिंग प्रॉब्लम है")
BREATHLESS = re.compile(r"मुझे (?:साँस|सांस|सास) नहीं आ रही है")


def retry_candidate(text):
    return bool(CLIPPED.fullmatch(text) or MUFFLED.fullmatch(text) or (FRAGMENT.fullmatch(text)
                and not NEGATED.fullmatch(text) and not POSITIVE.fullmatch(text)
                and not re.search(r"(?:ब्रीदिंग|सांस|साँस|चेस्ट|खून|बेहोश|दर्द|में)",text)))


def recover_clipped(text, audio, transcribe, infer, *, save_parts=None):
    """Only retry the observed ambiguity, never clear symptoms or extra clauses."""
    if infer is None or not 16000 <= audio.size <= 4 * 16000 or not retry_candidate(text):
        return text
    from speaker_split import separate

    def read_at(samples, rate):
        view = np.interp(np.arange(0, samples.size, rate), np.arange(samples.size), samples)
        # Match the 16-bit sample format used on the wire.
        return transcribe((view * 32768).astype("<i2").astype(np.float32) / 32768)

    # Require two complete positive readings before forwarding a clearer
    # warning. Never turn a fragment into a negative or a transaction.
    muffled = not CLIPPED.fullmatch(text) and MUFFLED.fullmatch(text)
    if muffled:
        first_read = read_at(audio, .95)
        if BREATHLESS.fullmatch(first_read) and BREATHLESS.fullmatch(read_at(audio, 1.03)):
            return first_read
        if POSITIVE.fullmatch(first_read) and POSITIVE.fullmatch(read_at(audio, 1.03)):
            return first_read

    # Three inexpensive reads of the original mixture can resolve a
    # truncated syllable before a contended separator uses the time budget.
    # The intact "mili" confusion always requires isolated speech below.
    if CLIPPED.fullmatch(text) and not text.endswith("मिली है"):
        for rate in (.97, 1.01, 1.03):
            reading = read_at(audio, rate)
            if not NEGATED.fullmatch(reading):
                break
        else:
            return reading

    # Separation is only a source of acoustic evidence. Require explicit
    # full-sentence denials across different frame alignments. Any other
    # reading, an unavailable separator or a slow check retains priority.
    parts = separate((audio*32768).astype("<i2").tobytes(), infer)
    if save_parts is not None:
        save_parts(parts)
    first = np.frombuffer(parts[0], "<i2").astype(np.float32) / 32768
    result = transcribe(first)
    if muffled:
        for pattern in (POSITIVE, BREATHLESS, CLIPPED):
            if pattern.fullmatch(result) and pattern.fullmatch(read_at(first, .95)):
                return result
        return text
    if not CLIPPED.fullmatch(text):
        # A broken positive cannot be turned into a denial. A broken
        # negative cannot be used as consent. Only recover complete phrases.
        if POSITIVE.fullmatch(result) and "नहीं" not in text and POSITIVE.fullmatch(read_at(first, .95)):
            return result
        if "नहीं" not in text:
            return text
    if not NEGATED.fullmatch(result) or not NEGATED.fullmatch(read_at(first, .95)):
        return text
    if NEGATED.fullmatch(read_at(first, 1.03)):
        return result
    return text


class IndicHindi:
    """AI4Bharat CTC Hindi. Keep the model warm and create a fresh stream per utterance."""

    def __init__(self, root):
        import sherpa_onnx
        self.model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(root / "model.int8.onnx"), tokens=str(root / "tokens.txt"), num_threads=speech_threads())

    def transcribe(self, audio):
        stream = self.model.create_stream()
        stream.accept_waveform(16000, audio)
        self.model.decode_stream(stream)
        # No fabricated confidence. Empty recognition stays empty.
        return stream.result.text.strip()


def load_voice(path):
    """Bound each CPU voice session. Piper's default pool scales with the whole machine per voice."""
    import onnxruntime as ort

    config = PiperConfig.from_dict(json.loads(path.with_suffix(".onnx.json").read_text(encoding="utf-8")))
    options = ort.SessionOptions()
    options.intra_op_num_threads = speech_threads()
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    return PiperVoice(config=config, session=session)


def _load_mixed(root):
    """A failed shared-drive read should not disable mixed speech for a whole worker."""
    import logging
    import time
    from hinglish import MixedSpeech

    for attempt in range(2):
        try:
            return MixedSpeech(root)
        except OSError as exc:
            if attempt or isinstance(exc, (FileNotFoundError, PermissionError, NotADirectoryError)):
                raise
            logging.warning("Hinglish model read failed (errno %s). Retrying once at startup", exc.errno)
            time.sleep(0.5)


def load_models(*, cpu_threads=4):
    """Prepare both languages before any caller joins, including the local fallback."""
    from faster_whisper import WhisperModel
    root = model_directory()
    decoder = WhisperModel(str(root / "whisper-small"), device="cpu", compute_type="int8",
                           cpu_threads=cpu_threads, local_files_only=True)
    if hindi_model() == "indic":
        decoder = {"en": decoder, "hi": IndicHindi(root / "indic-hi")}
        if os.getenv("VOCURA_LOCAL_HINGLISH") == "1":
            import logging
            try:
                decoder["mix"] = _load_mixed(root / "hinglish-v2")
            except Exception as exc:
                logging.warning("Using standard local speech. Hinglish model unavailable (%s)", type(exc).__name__)
    voices = {lang: load_voice(root / (name + ".onnx"))
              for lang, name in [("en", "en_US-lessac-medium"), ("hi", "hi_IN-pratham-medium")]}
    return decoder, voices


# Whisper Small uses 100 frames per second. Keep two seconds of trailing
# context even at the short-turn limit. Never shorten real input samples.
SHORT_SAMPLES = 8 * 16000
SHORT_FRAMES = 1000
# Additional tail for quiet identity and number turns. Keep the complete
# recording, original search and confidence alignment, and no language probe.
PRIVATE_FRAMES = 1400


def private_frames(samples):
    """16 kHz, 100 features/s. Keep at least three seconds of padding."""
    return 600 if samples <= 3 * 16000 else PRIVATE_FRAMES


def speech_windows(samples):
    """Cut long 16 kHz mono audio near the quietest 160 ms interval.
    Adjacent views cover every sample once. Keep at least a second at the end.
    """
    while len(samples) > 7 * 16000:
        energy = np.abs(samples[48000:96000].astype(np.float64)).reshape(-1,160).mean(axis=1)
        cut = 48000 + 160 * (int(np.convolve(energy, np.ones(16), mode="valid").argmin()) + 8)
        yield samples[:cut]
        samples = samples[cut:]
    yield samples


def clear_short_turn(audio):
    """Keep full context on low-contrast audio. This cannot identify speakers."""
    if not 16000 <= len(audio) <= SHORT_SAMPLES:
        return False
    # Power in 20 ms blocks. Ignore edge outliers and require 28 dB
    # between quiet and strong frames. One PCM count bounds the floor.
    frames = audio[:len(audio)//320*320].reshape(-1,320)
    quiet, strong = np.percentile(np.mean(frames**2, axis=1), [10,90])
    return bool(strong >= (quiet + 1 / 32768**2) * 10**2.8)


def only_silence_after(audio, end):
    """Is everything after `end` seconds at least 25 dB below the caller's voice? Allows .2 s for a late word end."""
    frames = audio[:len(audio)//320*320].reshape(-1,320)
    power = np.mean(frames**2, axis=1)
    rest = power[int((end + .2) * 50):]
    return not rest.size or bool(rest.max() < np.percentile(power, 90) / 10**2.5)


def quiet_parts(audio):
    """[(start, end, levelled samples)] of speech much quieter than the rest: the recogniser often skips it.

    A caller may turn away, or run out of breath. Levels only choose what to read again. They never drop anything."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    options = VadOptions(min_silence_duration_ms=300, min_speech_duration_ms=250, speech_pad_ms=60)
    frames = audio[:len(audio)//320*320].reshape(-1,320)
    if not len(frames):
        return []
    loud = np.percentile(np.mean(frames**2, axis=1), 90)
    rest = np.array(audio, dtype=np.float32)
    for part in get_speech_timestamps(rest.copy(), options):
        if np.mean(audio[part["start"]:part["end"]]**2) > loud / 10**1.5:  # within 15 dB: the ordinary reading has it
            rest[part["start"]:part["end"]] = 0
    peak = float(np.abs(rest).max())
    if peak < 1e-4:  # three steps of a 16 bit recording
        return []
    rest = np.clip(rest * min(.6 / peak, 60), -1, 1)
    return [(part["start"] / 16000, part["end"] / 16000, rest[part["start"]:part["end"]])
            for part in get_speech_timestamps(rest, options)]


# Words that only agree. From a quiet part they are never used: they could be somebody else's.
AGREES = re.compile(r"(?:\W*\b(?:yes|yeah|yep|yup|ok|okay|sure|correct|right|confirm|confirmed|fine|please|go ahead|book|do|it|that|this|"
                    r"slot|thanks|thank you|haan|han|haa|ji|theek|hai)\b)+\W*", re.IGNORECASE)
class TurnFeatures:
    """Reuse the language probe only on the same PCM array with default padding.

    Attached to the per-decode shallow handle, never the shared Whisper model.
    """
    def __init__(self, extract, audio, features):
        self.extract, self.audio, self.features = extract, audio, features

    def __getattr__(self, name):
        return getattr(self.extract, name)

    def __call__(self, audio, *args, **kwargs):
        if audio is self.audio and not args and (not kwargs or kwargs == {"chunk_length": None}):
            return self.features
        return self.extract(audio, *args, **kwargs)


def reuse_first_window(model, *, short=False, frames=SHORT_FRAMES):
    """Share exactly one identical encoder input between detection and transcription.

    The shallow handle owns the hook, never the shared model. A different
    feature shape, changed samples or later window always uses normal encoding.
    Dropping the handle at the end of decode releases all utterance data.
    """
    local = copy(model)
    first = None

    def encode(features):
        nonlocal first
        if first is None:
            # CTranslate2 can encode variable lengths. Only shorten the
            # standard 30 s window of a known short, single-window utterance.
            # Other backends and longer utterances keep the original path.
            if short and features.shape[-1] == 3000:
                try:
                    output = model.encode(features[..., :frames])
                except (RuntimeError, ValueError):
                    output = model.encode(features)
            else:
                output = model.encode(features)
            first = (features.copy(), output)
            return output
        if np.array_equal(features, first[0]):
            return first[1]
        return model.encode(features)

    local.encode = encode
    return local


def english_lead(language, confidence, ranked):
    """Require strong English support with little competing Hindi evidence."""
    if language != "en" or confidence < .80 or not ranked:
        return False
    scores = dict(ranked)
    return (scores.get("hi", 1) + scores.get("ur", 1) <= .10
            and scores.get("en", 0) >= .80)


def language_window(samples, normal_frames):
    """Bound only the zero padding for a public Hindi language check.

    Always keep the whole utterance and at least two seconds of context
    on shortened inputs. Very long inputs keep the normal Whisper path.
    """
    seconds = (samples + 15999) // 16000
    return min(normal_frames, max(600, (seconds + 2) * 100))


# During a digit prompt we deliberately skip public language detection.
# A patient can still interrupt in English. Indic CTC has no Latin tokens.
# A complete phonetic time phrase can request a *local* second reading.
# Both readings must agree on the day and period. Never accept arbitrary
# alternate text for a number, person, symptom, negation or confirmation.
SPOKEN_TIME = re.compile(
    r"(?:(?:(?:आ|अ|ए|इ|आई)?ल|(?:ई|आई|आइ) विल) गो(?: ?(?:ओवर|और))? )?"
    r"ट[ुूो ]?म[ाोॉ]{1,2}रो? (आफ्टरन[ूु]न|मॉर्निंग|मॉर्निग)")
ENGLISH_TIME = re.compile(
    r"(?:(?:i'll|i will|i can) (?:come|go)(?: over)? |i prefer )?tomorrow (morning|afternoon)")


def local_time_readback(text, audio, whisper):
    """Return English only for concordant, intact time preferences."""
    match = SPOKEN_TIME.fullmatch(text)
    if not match or not 16000 <= len(audio) <= 6 * 16000:
        return None
    expected = "morning" if match[1].startswith("मॉ") else "afternoon"
    try:
        parts, _ = reuse_first_window(whisper, short=True).transcribe(
            audio, language="en", task="transcribe", beam_size=1,
            temperature=0.0, condition_on_previous_text=False, max_new_tokens=24)
        parts = list(parts)
        if len(parts) != 1 or parts[0].no_speech_prob >= .6:
            return None
        candidate = parts[0].text.strip()
        alternate = ENGLISH_TIME.fullmatch(candidate.lower().rstrip(".!?"))
        if alternate and alternate[1] == expected:
            return candidate
    except (RuntimeError, ValueError, TypeError, IndexError):
        pass
    return None


class LocalRecognizer(stt.STT):
    def __init__(self, language, decoder, *, cloud=None):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self.language = 'hi' if language.startswith('hi') else 'en'
        self.decoder = decoder
        self.cloud = cloud
        self._hybrid = cloud
        self._automatic = cloud is not None and (
            getattr(cloud, "language_code", None) == "unknown" or os.getenv("VOCURA_HYBRID_AUTO_EN") == "1")
        self.recheck = lambda: False
        self.separator = None
        self.observe = None
        self.allow_short = lambda: True
        self.allow_private_window = lambda: False
        self.collecting_digits = lambda: False
        self.pending_decode = None
        self.public_turn = lambda: False
        self.allow_mixed = lambda: True
        self.on_blank = None

    def set_language(self, code):
        """Keep the original provider and privacy callbacks across switches."""
        self.language = "hi" if code == "hi-IN" else "en"
        self.cloud = self._hybrid if self.language == "hi" or self._automatic else None
        if self.cloud:
            self.cloud.language_code = "hi-IN" if self.language == "hi" else "unknown"
            self.cloud.hindi_until = 0.0
            self.cloud.expansion = self.language == "hi" and os.getenv("VOCURA_HI_EXPANSION") == "1"

    @staticmethod
    def _samples(frame):
        if frame.sample_rate != 16000:
            resampler = rtc.AudioResampler(frame.sample_rate, 16000, num_channels=frame.num_channels)
            frame = rtc.combine_audio_frames(resampler.push(frame) + resampler.flush())
        samples = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
        if frame.num_channels == 1:
            return samples[:, 0].astype(np.float32)
        return samples.mean(axis=1, dtype=np.float32)

    def _public_mixed(self, audio, original):
        from hinglish import public_reading
        if not self.allow_mixed() or self.collecting_digits():
            return None
        mixed = public_reading(self.decoder["mix"], audio, original)
        if mixed and self.allow_mixed() and not self.collecting_digits():
            code = "hi" if re.search(r"[\u0900-\u097f]", mixed) else "en"
            return stt.SpeechData(language=code, text=mixed)
        return None

    def decode(self, frame, *, detect_hindi=False, secondary=False):
        samples = self._samples(frame)
        # Only public local turns. Keep one final transcript and one server
        # decision, never submit individual windows as commands or consent.
        if (detect_hindi and not secondary and self.language == "hi" and self.cloud is None
                and isinstance(self.decoder,dict) and "mix" in self.decoder
                and 7*16000 < len(samples) <= 60*16000
                and os.getenv("VOCURA_LONG_MIXED","1") == "1" and frame.num_channels == 1
                and self.allow_mixed() and not self.collecting_digits()):
            parts = []
            for window in speech_windows(samples):
                if not self.allow_mixed() or self.collecting_digits() or self.language != "hi":
                    break
                part = self.decode(rtc.AudioFrame(window.astype("<i2").tobytes(),16000,1,len(window)),
                                   detect_hindi=True)
                if not part.text.strip() or part.language not in ("hi","en"):
                    break
                parts.append(part)
            else:
                if self.allow_mixed() and not self.collecting_digits() and self.language == "hi":
                    text = " ".join(p.text.strip() for p in parts)
                    # The assembled text still passes the same server checks
                    # as a single utterance. Never drop a suffix to fit a limit.
                    if len(text)<=3000:
                        return stt.SpeechData(language="hi" if any(p.language=="hi" for p in parts) else "en",
                                              text=text)
        audio = samples / 32768.0
        language = self.language
        decoder = self.decoder[language] if isinstance(self.decoder, dict) else self.decoder
        # Probe public turns only. Keep short Hindi acknowledgements and
        # verification on the selected decoder. Ambiguity keeps the current language.
        bilingual = (detect_hindi and isinstance(self.decoder, dict)
                     and isinstance(self.decoder.get("hi"), IndicHindi)
                     and (language == "en" or (len(audio) >= 24000 and "en" in self.decoder)))
        original = None
        opening = (detect_hindi and not secondary and isinstance(self.decoder, dict)
                   and isinstance(self.decoder.get("hi"), IndicHindi) and "mix" in self.decoder
                   and 16000 <= len(audio) <= 30 * 16000
                   and self.allow_mixed() and not self.collecting_digits())
        # On a known public Hindi turn the native decoder usually has to
        # run anyway. Reuse its output if a switch still needs checking.
        followup = (bilingual and language=="hi" and not secondary and self.cloud is None
                    and len(audio)<=7*16000 and self.public_turn() and not self.collecting_digits())
        if (opening and language == "hi") or followup:
            original = self.decoder["hi"].transcribe(audio)
            if followup:
                from hinglish import DIRECT_FOLLOWUP, PUBLIC_FACILITY
                if ((PUBLIC_FACILITY.fullmatch(original)
                     or (len(audio)<=4*16000 and DIRECT_FOLLOWUP.fullmatch(original)))
                        and self.public_turn() and not self.collecting_digits()):
                    return stt.SpeechData(language="hi",text=original)
            if opening and (result := self._public_mixed(audio, original)):
                return result
        if bilingual:
            decoder = self.decoder["en"]
        short = ((language == "en" or bilingual) and (self.cloud is None or detect_hindi)
                 and self.allow_short() and (clear_short_turn(audio) or (secondary and len(audio) <= 6*16000)))
        private = (language == "en" and not secondary and not detect_hindi
                   and not short and self.allow_private_window() and clear_short_turn(audio))
        if bilingual or short or private:
            decoder = reuse_first_window(decoder, short=short or private,
                                         frames=private_frames(len(audio)) if private else SHORT_FRAMES)
        unsupported=None
        if bilingual:
            consistent_english = False
            try:
                # Keep the existing transcription window. When Hindi is
                # selected the English decoder is usually needed only for
                # language ID. Avoid encoding 30 s of padding for short turns.
                # If the caller switches to English, transcribe the original
                # audio with the ordinary context, never the probe handle.
                probe = decoder
                if language == "hi" and not secondary and self.allow_short():
                    normal = SHORT_FRAMES if short else 3000
                    frames = language_window(len(audio), normal)
                    if frames < normal:
                        probe = reuse_first_window(self.decoder["en"], short=True, frames=frames)
                features = decoder.feature_extractor(audio)
                decoder.feature_extractor = TurnFeatures(decoder.feature_extractor, audio, features)
                window = features[..., :-1]
                detected, confidence, ranked = probe.detect_language(features=window)
                # A short probe must never decide a switch on its own. If
                # English leads, recheck with the standard transcription
                # window. Its encoding is reusable for the English decode.
                if probe is not decoder and detected == "en":
                    shorter = english_lead(detected, confidence, ranked)
                    detected, confidence, ranked = decoder.detect_language(features=window)
                    # These are two views of the same sound, not independent
                    # probabilities. Never add them or change the call's
                    # reply language on acoustic evidence alone.
                    # One-word acknowledgements can fool both windows.
                    # Retain the stronger threshold for short answers.
                    consistent_english = (len(audio) >= 3 * 16000 and shorter
                                          and english_lead(detected, confidence, ranked))
                # Whisper can split support between Hindi and Urdu on Hindi
                # speech. Only choose the supported Hindi decoder when English
                # is far behind and Hindi itself has substantial support.
                if detected == "ur" and ranked:
                    scores = dict(ranked)
                    if scores.get("hi", 0) >= 0.25 and scores.get("en", 1) < 0.02:
                        detected = "hi"
            except (RuntimeError, ValueError, IndexError, TypeError):
                detected = None
            if detected not in (None,"hi","ur","en") and confidence>=.95 and len(audio)>=40000:
                unsupported=detected
            switch = detected == "en" and (confidence >= .90 or consistent_english)
            if detected == "hi" or (language == "hi" and not switch):
                decoder = self.decoder["hi"]
            else:
                language = "en"
        if isinstance(decoder, IndicHindi):
            # Reuse this turn's reading when the optional path defers.
            text = original if original is not None else decoder.transcribe(audio)
            # An English browser can still begin in Hinglish. Only use
            # the optional decoder after language ID chose Hindi. Do not
            # pin the next language or re-run the first Hindi decode.
            if opening and language == "en" and original is None:
                if result := self._public_mixed(audio, text):
                    return result
            if (not secondary and not detect_hindi and isinstance(self.decoder, dict)
                    and "en" in self.decoder and self.collecting_digits()):
                recovered = local_time_readback(text, audio, self.decoder["en"])
                if recovered:
                    return stt.SpeechData(language="en", text=recovered)
            return stt.SpeechData(language=unsupported or "hi", text=text)
        # The bounded background pass needs no word timestamps or sampling retries.
        options = {"temperature":0.0, "max_new_tokens":64} if secondary else {}
        if language == "hi":
            # Keep the smaller Whisper-only installation usable. No answer,
            # symptom, identity or verification code is primed. Avoid long
            # sampling retries on code switches.
            options["temperature"] = 0.0
            options["initial_prompt"] = (
                "अस्पताल में मरीज की appointment, booking और registration. "
                "Clinic, time, doctor, report, staff और patient number.")
        whole = (short or private) and language == "en" and not secondary
        if whole:
            # Speech needs about 4 tokens a second. Without a limit a decoder that repeats itself goes on for 200 or more.
            options["max_new_tokens"] = 24 + 8 * len(audio) // 16000
        segments, info = decoder.transcribe(
            audio, language=language, beam_size=1 if secondary else 3, word_timestamps=not secondary,
            condition_on_previous_text=False, task="transcribe", **options)
        parts = []
        for segment in segments:
            if segment.no_speech_prob < 0.6:
                parts.append(segment)
            # Reading the silence after the last word invents words and can take over a minute in retries.
            if whole and only_silence_after(audio, segment.end):
                break
        words = [word.probability for part in parts for word in (part.words or [])]
        text = ' '.join(part.text.strip() for part in parts).strip()
        if language == "en" and not secondary:
            text = self._with_quiet_parts(audio, text, [word for part in parts for word in (part.words or [])])
        return stt.SpeechData(language=unsupported or info.language, text=text, confidence=min(words) if words else 0.0)

    def _with_quiet_parts(self, audio, text, words):
        """Add what was said much more quietly in the same turn: "I need an appointment ... I can't breathe".

        A quiet part can add a warning or take a yes back. It can never agree, and a yes with something unreadable
        beside it is dropped, so that the caller is asked again."""
        before, after = [], []
        english = self.decoder["en"] if isinstance(self.decoder, dict) else self.decoder
        for start, end, part in quiet_parts(audio)[:3]:
            if any(start <= (word.start + word.end) / 2 <= end for word in words):
                continue  # already read
            padded = np.concatenate([np.zeros(4800, np.float32), part[:SHORT_SAMPLES], np.zeros(4800, np.float32)])
            segments, _ = reuse_first_window(english, short=True).transcribe(
                padded, language="en", beam_size=3, word_timestamps=False, condition_on_previous_text=False, task="transcribe",
                temperature=0.0, max_new_tokens=24 + 8 * len(padded) // 16000)
            said = " ".join(segment.text.strip() for segment in segments if segment.no_speech_prob < 0.6).strip()
            if not said and AGREES.fullmatch(text):
                return ""
            if said and not AGREES.fullmatch(said):
                (before if words and end <= words[0].start + .1 else after).append(said)
        return " ".join([*before, *filter(None, [text]), *after])

    async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        import time
        started = time.monotonic()
        frame = rtc.combine_audio_frames(buffer)
        # Capture the speech epoch before a slow decode. A later utterance
        # must cancel the repair even if this recognition finishes last.
        blank = self.on_blank() if self.on_blank and .7 <= frame.duration <= 4 else None
        text = None
        if self.cloud is not None:
            pcm = self._samples(frame).astype("<i2").tobytes()
            text = await self.cloud.recognize(pcm)
        if text:
            data = stt.SpeechData(language=getattr(text,"language_hint",None) or self.language, text=text)
        elif ((self.language == "en" and self.cloud is not None and self.cloud.allowed())
              or (self.public_turn() and (self.cloud is None or self.cloud.allowed()))):
            data = await asyncio.to_thread(self.decode, frame, detect_hindi=True)
        else:
            data = None
            pending, self.pending_decode = self.pending_decode, None
            if pending and self.collecting_digits() and self.language == "en":
                from decode_ahead import same_speech
                prefix, task = pending
                if same_speech(prefix, frame):
                    data = await task
                    if not self.collecting_digits() or self.language != "en":
                        data = None
            if not data or not data.text.strip():
                data = await asyncio.to_thread(self.decode, frame)
        if self.observe:
            result_saved = False
            tracks = []  # Owned by this turn only. Never reuse across callers or retries.
            if self.cloud is None:
                pcm = self._samples(frame).astype("<i2").tobytes()
            if (not text and self.separator and self.recheck() and data.language == "hi"
                    and retry_candidate(data.text) and 32000 <= len(pcm) <= 128000):
                try:
                    audio = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
                    result = await asyncio.wait_for(asyncio.to_thread(
                        recover_clipped, data.text, audio, self.decoder["hi"].transcribe,
                        self.separator, save_parts=tracks.append), 2.5)
                    if self.recheck() and result != data.text:
                        data = stt.SpeechData(language="hi", text=result)
                        result_saved = True
                except TimeoutError:
                    import logging
                    logging.warning("Local syllable check exceeded deadline")
                except Exception:
                    # Original uncertain warning retains urgent priority on failure.
                    import logging
                    logging.warning("Local syllable check unavailable")
            if tracks and result_saved:
                self.observe(data.text, pcm, tracks[0])
            else:
                self.observe(data.text, pcm)
        if blank and not data.text.strip():
            blank()
        # One-shot binding to this exact transcript. Never substitute a
        # language prompt for the original words needed by safety screening.
        self.language_repair_text=(data.text if data.language not in ("hi","en","unknown","ur",None)
                                   and frame.duration>=2 and len(data.text.split())>=3 else None)
        observer = getattr(self, "on_segment", None)
        if observer and data.text.strip():
            observer(data.text, origin="hybrid_cloud" if text else "local",
                     language=data.language if data.language in ("en", "hi") else "unknown",
                     stt_ms=round((time.monotonic()-started)*1000), segment_ms=round(frame.duration*1000))
        return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[data])


def for_playback(text):
    """Read the emergency number digit by digit, preserving the displayed reply."""
    text = re.sub(r"(?i)\b(call|dial) 112\b", r"\1 one one two", text)
    text = re.sub(r"(?<!\w)112 (?=पर कॉल|डायल)", "एक एक दो ", text)
    return re.sub(r"\bDr\.? (?=[A-Z])", "Doctor ", text)


class LocalSpeech(tts.TTS):
    def __init__(self, language, voices):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=22050, num_channels=1)
        self.voices = voices
        self.update_options(target_language_code=language)

    def update_options(self, *, target_language_code):
        self.language = 'hi' if target_language_code.startswith('hi') else 'en'

    def synthesize(self, text, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        return LocalUtterance(self.voices[self.language], tts=self, input_text=text, conn_options=conn_options)


class LocalUtterance(tts.ChunkedStream):
    def __init__(self, voice, **kwargs):
        super().__init__(**kwargs)
        self.voice = voice

    async def _run(self, output_emitter):
        # Piper yields sentence by sentence. Start playout before synthesizing
        # the rest, and stop pulling new sentences when the caller interrupts.
        import time
        started = time.monotonic()
        first = getattr(getattr(self, "_tts", None), "on_first_pcm", None)
        chunks = iter(self.voice.synthesize(for_playback(self.input_text)))
        output_emitter.initialize(request_id=utils.shortuuid(), sample_rate=self.voice.config.sample_rate,
                                  num_channels=1, mime_type='audio/pcm')
        while (chunk := await asyncio.to_thread(next, chunks, None)) is not None:
            if first:
                first(self.input_text, round((time.monotonic()-started)*1000))
                first = None
            output_emitter.push(chunk.audio_int16_bytes)
