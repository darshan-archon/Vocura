"""Probe only the pinned synthetic warning, once, with a designated free key."""
import hashlib
import io
import os
from pathlib import Path
import sys
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/voice"))
from sarvam_rest import transcribe, valid_key, Rejected


def main():
    key = os.getenv("VOCURA_FREE_STT_KEY", "")
    if sys.argv[1:] != ["--confirmed-free-only"] or not valid_key(key):
        raise SystemExit("Use the Compose probe with an explicitly confirmed free credential")
    clip = (ROOT / "tests/browser/urgent.wav").read_bytes()
    if hashlib.sha256(clip).hexdigest() != "08861d6267bcfa12276d3eb974610edaf579e6d1e1b1c126d8fb7598ff52023b":
        raise SystemExit("Unexpected probe audio")
    with wave.open(io.BytesIO(clip)) as wav:
        x = np.frombuffer(wav.readframes(wav.getnframes()), "<i2")
        pcm = np.interp(np.arange(0, len(x), wav.getframerate()/16000), np.arange(len(x)), x)
    ledger = ROOT / ".runtime/voices/sarvam-auth-v1.reserve"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("x") as out:
        out.write("2")
    try:
        text = transcribe(key, pcm.astype("<i2").tobytes(), language_code="unknown", timeout=10)
    except Rejected as exc:
        raise SystemExit(f"Sarvam HTTP {exc.status}. Check access. No retry attempted.") from None
    except Exception as exc:
        raise SystemExit(f"Probe unavailable ({type(exc).__name__})") from None
    if not text.strip():
        raise SystemExit("HTTP 200 with empty transcription")
    print("Sarvam HTTP 200. Nonempty transcript returned.")


if __name__ == "__main__":
    main()
