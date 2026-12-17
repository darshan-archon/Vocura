"""Offline speech for the synthetic demo: faster-whisper recognition and Piper synthesis, all on the worker CPU.

Recognition is final-only: LocalRecognizer decodes a finished utterance (LiveKit's VAD cuts it) and emits one
FINAL_TRANSCRIPT, never INTERIM_TRANSCRIPT (interim_results=False). Interim recognition is a property of the
Sarvam configuration only (see providers.CAPABILITIES). Models are read from SPEECH_MODELS (prepare_models.py).
"""
import asyncio

import numpy as np
from livekit import rtc
from livekit.agents import stt, tts, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from piper_tts import PiperVoice

from providers import model_directory


def load_models():
    """Load the heavy models once (worker prewarm); per-call objects below only take them and set the language."""
    from faster_whisper import WhisperModel
    decoder = WhisperModel(str(model_directory() / 'whisper-small'), device='cpu', compute_type='int8',
                           cpu_threads=4, local_files_only=True)
    voices = {lang: PiperVoice.load(model_directory() / (name + '.onnx'))
              for lang, name in [('en', 'en_US-lessac-medium'), ('hi', 'hi_IN-pratham-medium')]}
    return decoder, voices


class LocalRecognizer(stt.STT):
    def __init__(self, language, decoder):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self.language = 'hi' if language.startswith('hi') else 'en'  # fixed per call, like the Sarvam configuration
        self.decoder = decoder

    def decode(self, frame):
        if frame.sample_rate != 16000:
            resampler = rtc.AudioResampler(frame.sample_rate, 16000, num_channels=frame.num_channels)
            frame = rtc.combine_audio_frames(resampler.push(frame) + resampler.flush())
        samples = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
        audio = samples.mean(axis=1, dtype=np.float32) / 32768.0
        # Bias spelling toward domain nouns for Hindi. Never prime a confirmation,
        # urgent phrase, identity, patient number or one-time code.
        context = ("अस्पताल, मरीज, अपॉइंटमेंट, समय, मुलाकात, चिकित्सक, पंजीकरण, बुकिंग, विभाग, रिपोर्ट, नंबर, स्टाफ।"
                   if self.language == "hi" else None)
        segments, info = self.decoder.transcribe(audio, language=self.language, beam_size=3, word_timestamps=True,
                                                 initial_prompt=context,
                                                 condition_on_previous_text=False, task='transcribe')
        parts = [segment for segment in segments if segment.no_speech_prob < 0.6]
        words = [word.probability for part in parts for word in (part.words or [])]
        return stt.SpeechData(language=info.language, text=' '.join(part.text.strip() for part in parts).strip(),
                              confidence=min(words) if words else 0.0)

    async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
        data = await asyncio.to_thread(self.decode, rtc.combine_audio_frames(buffer))
        return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[data])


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
        pcm = await asyncio.to_thread(lambda: b''.join(chunk.audio_int16_bytes for chunk in self.voice.synthesize(self.input_text)))
        output_emitter.initialize(request_id=utils.shortuuid(), sample_rate=self.voice.config.sample_rate,
                                  num_channels=1, mime_type='audio/pcm')
        output_emitter.push(pcm)
