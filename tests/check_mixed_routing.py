"""Compare protected local selection on the same VAD frames without logging speech."""
import asyncio, json, sys, os
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import numpy as np
import hinglish
from local_speech import LocalRecognizer, load_models
from check_quiet_dialogue import segments
from score_speech import errors, read_pcm


async def run(root):
    # Match the old unwindowed selection for the decoder-only comparison.
    os.environ["VOCURA_LONG_MIXED"]="0"
    os.environ["VOCURA_MIXED_BEAM"]="0"
    models,_=load_models(cpu_threads=2)
    recognizer=LocalRecognizer("hi-IN",models)
    totals=Counter()
    select=hinglish.public_reading
    import sherpa_onnx
    create=sherpa_onnx.OnlineRecognizer.from_transducer
    def beam(**kw):
        kw.update(decoding_method="modified_beam_search",max_active_paths=4)
        return create(**kw)
    with patch.object(sherpa_onnx.OnlineRecognizer,"from_transducer",beam):
        alt=hinglish.MixedSpeech(Path(os.environ["SPEECH_MODELS"])/"hinglish-v2")
    for row in json.loads((root/"mix.json").read_text(encoding="utf8")):
        if row["split"]!="test":
            continue
        pcm=read_pcm(root/(row["id"]+".audio"))
        frames=await segments(np.frombuffer(bytes(6400)+pcm+bytes(64000),"<i2"))
        variants={key:[] for key in ("production","beam","raw_diagnostic","raw_beam")}
        for f in frames:
            cache=[]
            def paired(model,audio,original):
                def decode(_):
                    if not cache:
                        cache.append(transcribe(audio))
                    return cache[0]
                with patch.object(model,"transcribe",decode):
                    before=select(model,audio,original)
                    candidate=alt.transcribe(audio)
                    with patch.object(alt,"transcribe",lambda _:candidate):
                        after=select(alt,audio,original)
                    choices.update(production=before,beam=after,raw_diagnostic=decode(audio),raw_beam=candidate)
                    return before if before and after else None
            choices={}
            transcribe=models["mix"].transcribe
            with patch.object(hinglish,"public_reading",paired):
                default=recognizer.decode(f,detect_hindi=True).text
            for k in variants:
                variants[k].append(choices.get(k) or default)
        for k,v in variants.items():
            score=errors(row["reference"]," ".join(v))
            totals[k]+=score["errors"]
        totals["words"]+=score["words"]
        totals["clips"]+=1
        print(dict(totals),flush=True)


if __name__=="__main__":
    asyncio.run(run(Path(sys.argv[1])))
