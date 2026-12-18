"""Offline paired telephone controls. No patient recordings or cloud credentials."""
import argparse
import base64
import json
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"services/voice"))
from check_acoustics import telephone
from check_indian_speech import CACHE, english, mix
from local_speech import IndicHindi, load_voice, model_directory, recover_clipped
from speaker_split import WEIGHTS, load_separator
from stress_local_speech import synthesize


def samples(saved):
    if saved:
        rows = [json.loads(line) for line in (CACHE/"paired20.jsonl").read_text().splitlines()]
        for i in [22,14,*range(28,40)]:
            yield i, rows[i]["expected"], base64.b64decode(rows[i]["audio"],validate=True)
    else:
        readers = list(english())[1::4]
        voice = load_voice(model_directory()/"hi_IN-pratham-medium.onnx")
        for i, phrase in enumerate(("मुझे ब्रीदिंग प्रॉब्लम नहीं है।","मुझे ब्रीदिंग प्रॉब्लम है।",
                                    "मुझे ब्रीदिंग प्रॉब्लम मिली है।","मुझे सांस नहीं आ रही है।",
                                    "मुझे ब्रीदिंग प्रॉब्लम नहीं है लेकिन पापा बेहोश हैं।")):
            data = synthesize(voice,phrase)
            for n,(_,reader) in enumerate(readers):
                yield f"{i}-{n}", "urgent" if i else "review", mix(data,reader,7)


def main(saved):
    infer = load_separator(model_directory()/WEIGHTS)
    model = IndicHindi(model_directory()/"indic-hi")
    for index, target, data in samples(saved):
        for codec, pcm in [("wide",data), ("phone",telephone(data))]:
            audio = np.frombuffer(pcm,"<i2").astype(np.float32)/32768
            original = model.transcribe(audio)
            start = time.monotonic()
            text = recover_clipped(original, audio, model.transcribe, infer)
            print(json.dumps(dict(index=index, target=target, codec=codec, original=original, text=text,
                                  elapsed=round(time.monotonic()-start,3))),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saved",action="store_true")
    main(parser.parse_args().saved)
