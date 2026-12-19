"""Paired endpoint replay of public, non-clinical audio. No transcripts logged."""
import asyncio
import json
import sys
from pathlib import Path

import numpy as np

from check_quiet_dialogue import segments
from local_speech import LocalRecognizer, load_models
from score_speech import errors, read_pcm
from worker import SPEECH_PAUSE


async def compare(root, *, mixed=False):
    decoder, _ = load_models(cpu_threads=2)
    if not isinstance(decoder, dict):
        raise ValueError("Set LOCAL_HINDI_MODEL=indic")
    if mixed and "mix" not in decoder:
        raise ValueError("Prepare the pinned weights and set VOCURA_LOCAL_HINGLISH=1")
    if "mix" in decoder and not mixed:
        raise ValueError("Use --mixed or turn off VOCURA_LOCAL_HINGLISH")
    rec = LocalRecognizer("hi-IN", decoder)
    thresholds = (SPEECH_PAUSE,) if mixed else (.43, SPEECH_PAUSE)
    totals = {pause: [0, 0, 0, 0, 0] for pause in thresholds}
    for i, row in enumerate(json.loads((root / "mix.json").read_text(encoding="utf8"))):
        if row["split"] != "test":
            continue
        pcm = read_pcm(root / (row["id"] + ".audio"))
        samples = np.frombuffer(bytes(6400) + pcm + bytes(64000), dtype="<i2")
        for pause in list(totals)[::1 if i%2 else -1]:
            turns = await segments(samples, pause=pause)
            results = [rec.decode(f, detect_hindi=True).text for f in turns]
            score = errors(row["reference"], " ".join(results))
            counts = [1, len(turns), results.count(""), score["errors"], score["words"]]
            totals[pause] = [x+y for x,y in zip(totals[pause], counts)]
        print("clips, turns, empty, errors, words", totals, flush=True)


if __name__ == "__main__":
    asyncio.run(compare(Path(sys.argv[1]), mixed="--mixed" in sys.argv[2:]))
