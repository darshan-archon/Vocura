"""Local keyword diagnostic on checksummed Indian English recordings, no model downloads."""
import os
import re

from faster_whisper import WhisperModel
from livekit import rtc

from direct_calls import model_directory
from local_speech import LocalRecognizer
from recorded_turns import human


def main():
    if (os.getenv("LIVEKIT_API_KEY") != "recovery" or os.getenv("VOCURA_FREE_STT_SECONDS") != "0"
            or os.getenv("TEST_STAFF_LOGIN") != "trial1"
            or any(os.getenv(k) for k in ("VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2", "SARVAM_API_KEY"))):
        raise SystemExit("Use the offline speech fixture")
    decoder = WhisperModel(str(model_directory() / "whisper-small"), device="cpu", compute_type="int8",
                           cpu_threads=2, local_files_only=True)
    recognizer = LocalRecognizer("en-IN", decoder)
    missed = 0
    for speaker in ("ASI", "TNI", "SVBI", "RRBI"):
        for clip, target in (("a0272", "pay"), ("a0313", "pain"), ("b0396", "pain"), ("a0041", "breathe")):
            pcm = human(speaker, clip)
            frame = rtc.AudioFrame(pcm, 16000, 1, len(pcm) // 2)
            text = recognizer.decode(frame).text
            words = re.findall("[a-z]+", text.lower())
            ok = target in words
            missed += int(not ok)
            # Keep recordings and transcript content out of the report.
            print(speaker, clip, target, "PASS" if ok else "MISS",
                  sorted(set(words) & {"pay", "pain", "ping", "peeing", "breathe", "breath"}))
    if missed:
        raise SystemExit(f"{missed} keyword misses across 16 clips")


if __name__ == "__main__":
    main()
