"""Offline noncommercial research. Never upload the separated tracks.

Use the voice environment. The public mode measures word errors on four public mixtures. The replay mode uses only locally saved synthetic study inputs and provider responses.
"""
import argparse
import asyncio
import base64
import hashlib
import json
import time
from unittest.mock import AsyncMock

import numpy as np

from check_indian_speech import CACHE, cases
from livekit import rtc
from local_speech import IndicHindi, LocalRecognizer, load_models, model_directory
from score_speech import errors
from speaker_split import OverlapReview, WEIGHTS, load_separator, separate


def public(infer):
    model = IndicHindi(model_directory() / "indic-hi")
    for case, pcm in cases():
        if not case["id"].startswith("mix-") or case["split"] != "overlap":
            continue
        start = time.monotonic()
        parts = separate(pcm, infer)
        elapsed = time.monotonic() - start
        def score(data):
            text = model.transcribe(np.frombuffer(data, "<i2").astype(np.float32)/32768)
            return errors(case["reference"], text)
        print(json.dumps(dict(id=case["id"], sha256=hashlib.sha256(pcm).hexdigest(),
                              seconds=round(elapsed,3), raw=score(pcm), tracks=[score(p) for p in parts])))


def saved():
    cache = {r["sha256"]:r["cloud"] for r in map(json.loads, (CACHE/"sarvam20.jsonl").read_text().splitlines())}
    for line in (CACHE/"paired20.jsonl").read_text().splitlines():
        row = json.loads(line)
        if (row["index"],row["condition"]) not in {
                (11,"warning7"),(11,"warning0"),(11,"overlap"),(11,"rain_phone"),(10,"overlap"),(10,"rain_phone")}:
            continue
        pcm = base64.b64decode(row.pop("audio"), validate=True)
        if hashlib.sha256(pcm).hexdigest() != row["sha256"]:
            raise ValueError("Unexpected study audio")
        yield row, pcm, cache[row["sha256"]]


def generated(voices):
    # Recreate the conditions without cloud access. Feed the observed primary
    # captions as a controlled fixture, never score them as fresh ASR.
    from check_masked_speech import PROMPTS, english, mix, rain, synthesize, telephone
    readers = list(english())[2::4]
    for index, text in [(10,"मेरी chest में pain नहीं है।"), (11,"मुझे breathing problem नहीं है।")]:
        pcm = synthesize(voices["hi"], PROMPTS[index][2])
        variants = [("overlap",mix(pcm, readers[index%4][1],7)), ("rain_phone",telephone(mix(pcm,rain(),8)))]
        if index == 11:
            target = synthesize(voices["hi"], PROMPTS[index][2])
            warning = synthesize(voices["en"], PROMPTS[2][2])
            variants += [(f"warning{db}", mix(target,warning,db)) for db in [7,0]]
        for condition, audio in variants:
            yield dict(index=index, condition=condition, simulated=True, sha256=hashlib.sha256(audio).hexdigest()), audio, text


async def replay(infer, use_saved):
    models, voices = load_models(cpu_threads=2)
    for row, pcm, caption in (saved() if use_saved else generated(voices)):
        cloud = AsyncMock()
        row["cloud"] = cloud.recognize.return_value = caption
        primary = LocalRecognizer("hi-IN",models,cloud=cloud)
        async def send(turn,tracks):
            row["tracks"] = tracks
        review = OverlapReview(infer,LocalRecognizer("en-IN",models),lambda:True,send)
        primary.observe = review.observe
        try:
            event = await primary.recognize(buffer=rtc.AudioFrame(pcm,16000,1,len(pcm)//2))
            text = event.alternatives[0].text
            if text != caption:
                raise ValueError("Primary transcript changed")
            start = time.monotonic()
            review.committed(text,row["sha256"])
            if review.task:
                await review.task
            row["elapsed"] = round(time.monotonic()-start,3)
            if "tracks" not in row:
                raise RuntimeError("Missing background result")
            print(json.dumps(row),flush=True)
        finally:
            await review.close()
            await primary.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["public","saved","generate"])
    args = parser.parse_args()
    infer = load_separator(CACHE/WEIGHTS)
    if args.mode == "public":
        public(infer)
    else:
        asyncio.run(replay(infer,args.mode == "saved"))
