"""Offline diagnostic. Can our English recognizer separate these different requests?

This uses synthetic speech only. No calls, language model, real voices or network.
A collision is a failed contrast, never a reason to rewrite a possible symptom.
"""
import os

import numpy as np
from faster_whisper import WhisperModel
from livekit import rtc

from direct_calls import audio, load_voice, model_directory
from local_speech import LocalRecognizer


def main():
    if (os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("TEST_STAFF_LOGIN") != "trial1"
            or os.getenv("VOCURA_FREE_STT_SECONDS") != "0" or any(os.getenv(k) for k in (
                "VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2", "SARVAM_API_KEY"))):
        raise SystemExit("Use the isolated offline voice fixture")
    root = model_directory()
    voice = load_voice(root / "en_US-lessac-medium.onnx")
    decoder = WhisperModel(str(root / "whisper-small"), device="cpu", compute_type="int8",
                           cpu_threads=2, local_files_only=True)
    recognizer = LocalRecognizer("en-IN", decoder)
    # Exercise the same synthesis order as the conversational fixture.
    for prompt in ("I need an appointment.", "I'm not sure where to start.",
                   "Can we do something else?", "What should I bring?"):
        audio(voice, prompt)
    failures = 0
    for line, keyword in ([("What about paying?", "paying"), ("What about pain?", "pain")] * 2
                          + [("What about my payment options?", "payment"), ("I have chest pain.", "pain")]):
        samples = np.frombuffer(audio(voice, line), np.int16)
        for leading, trailing in ((350, 520), (0, 0)):
            padded = np.pad(samples, (leading * 16, trailing * 16))
            frame = rtc.AudioFrame(padded.tobytes(), 16000, 1, len(padded))
            for private in (True, False):
                recognizer.allow_private_window = lambda p=private: p
                recognizer.allow_short = lambda p=private: not p
                result = recognizer.decode(frame).text
                ok = keyword in result.lower().strip(" .?!").split()
                failures += int(not ok)
                print("PASS" if ok else "MISS", line, leading, trailing, "private" if private else "short", result)
    if failures:
        raise SystemExit(f"{failures} keyword misses across 24 correlated decodes")


if __name__ == "__main__":
    main()
