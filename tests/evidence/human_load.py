"""Concurrent offline recognition only. No cloud, hospital, retained clips or transcript output."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from collections import Counter
from zipfile import ZipFile
from io import BytesIO
from time import monotonic
from statistics import median
import json
from livekit import rtc
import prepare_indian_english as bank
from local_speech import load_models, LocalRecognizer
from score_speech import read_pcm, errors

ROOT=Path("/fixtures")
bank.CACHE=ROOT
def recordings(group):
    if group=="en":
        for i,speaker in enumerate(bank.SPEAKERS):
            with ZipFile(bank.verified(speaker)) as archive:
                for n in range(85+i*4,89+i*4):
                    key=f"arctic_a{n:04d}"
                    yield archive.read(f"{speaker}/transcript/{key}.txt").decode(),read_pcm(BytesIO(archive.read(f"{speaker}/wav/{key}.wav")))
    else:
        root=ROOT/"sample"
        for case in json.loads((root/(group+".json")).read_text()):
            if case["split"]=="test":
                yield case["reference"], read_pcm(root/(case["id"]+".audio"))

def run():
    barrier=Barrier(3,timeout=120)
    def replay(group):
        model,_=load_models(cpu_threads=2)
        if "mix" not in model: raise RuntimeError("Missing mixed speech weights")
        rec=LocalRecognizer("en-IN" if group=="en" else "hi-IN",model)
        durations=[]
        totals=Counter()
        for n,(ref,pcm) in enumerate(recordings(group)):
            f=rtc.AudioFrame(pcm,16000,1,len(pcm)//2)
            if n<16: barrier.wait()
            start=monotonic()
            result=rec.decode(f,detect_hindi=True)
            durations.append(round(1000*(monotonic()-start)))
            totals.update(errors(ref,result.text))
        return dict(group=group,clips=len(durations),**totals,wer=round(totals["errors"]/totals["words"],4),
                    concurrent_median_ms=median(durations[:16]),concurrent_max_ms=max(durations[:16]))
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(replay,("en","hi","mix")): print(json.dumps(result),flush=True)

if __name__=="__main__":
    run()
