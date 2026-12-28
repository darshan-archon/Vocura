"""Replay 16 pinned public CoSHE clips. Offline by default. No transcript files."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from score_speech import errors

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"services/voice"))
from sarvam_rest import transcribe, valid_key, Rejected

PREPARE = """
import asyncio, numpy as np, sys, struct
from check_quiet_dialogue import segments
from score_speech import read_pcm
from pathlib import Path

async def send():
    for name in sys.argv[1:]:
        pcm=read_pcm(Path('/fixtures')/(name+'.audio'))
        frames=await segments(np.frombuffer(bytes(6400)+pcm+bytes(64000),'<i2'))
        for f in frames:
            frame=bytes(f.data)
            # Keep requests below 30 seconds. Preserve every sample.
            while len(frame)>30*32000:
                search=np.frombuffer(frame[24*32000:29*32000],'<i2')
                energy=np.abs(search.astype(float)).reshape(-1,160).mean(axis=1)
                pos=int(np.convolve(energy,np.ones(16),'valid').argmin())+8
                cut=24*32000+320*pos
                sys.stdout.buffer.write(struct.pack('<I',cut)+frame[:cut])
                frame=frame[cut:]
            sys.stdout.buffer.write(struct.pack('<I',len(frame))+frame)
        sys.stdout.buffer.write(bytes(4))
asyncio.run(send())
"""


def prepare():
    root=ROOT/".runtime/voices/unseen-mix-148"
    manifest=(root/"mix.json").read_bytes()
    h=hashlib.sha256(manifest)
    rows=json.loads(manifest)
    for row in rows:
        if not re.fullmatch("mix-[0-9]+",row["id"]) or row["split"]!="test":
            raise ValueError("Unexpected fixture")
        h.update(hashlib.sha256((root/(row["id"]+".audio")).read_bytes()).digest())
    if h.hexdigest()!="89bae6aa3b8abfcf5c45ab761cea5a8b2e0e923a2ee48665bbdd370f3aca8dff":
        raise ValueError("Mixed fixture digest mismatch")
    data=subprocess.check_output(["docker","run","--rm","--network","none","--pull=never",
        "--cpus","2","-e","SERVICE_TOKEN=fixture","-e","PYTHONPATH=/app:/tests","-e","STT_PROVIDER=local",
        "-v",f"{ROOT/'tests'}:/tests:ro","-v",f"{root}:/fixtures:ro",
        "vocura-voice:latest","python","-B","-c",PREPARE,*(r["id"] for r in rows)],timeout=180)
    clips=[]
    pos=0
    for row in rows:
        frames=[]
        while pos+4<=len(data):
            n=int.from_bytes(data[pos:pos+4],"little")
            pos+=4
            if not n:
                break
            if n>30*32000 or n%2 or pos+n>len(data):
                raise ValueError("Invalid frame")
            frames.append(data[pos:pos+n])
            pos+=n
        if not frames:
            raise ValueError("Empty clip")
        clips.append(frames)
    count=sum(map(len,clips))
    seconds=sum(math.ceil(len(f)/32000) for clip in clips for f in clip)
    print("requests, rounded seconds",count,seconds,flush=True)
    if pos!=len(data) or count!=40 or seconds>440:
        sys.exit("Unexpected endpoints or budget")
    return rows,clips


def run():
    rows,clips=prepare()
    if sys.argv[1:]!=["--confirmed-free-only"]:
        return
    key=os.getenv("SARVAM_API_KEY")
    if not valid_key(key):
        sys.exit("Missing free credential")
    totals=[0]*4
    for i,(row,clip) in enumerate(zip(rows,clips)):
        start=time.monotonic()
        try:
            texts=[transcribe(key,f,timeout=18) for f in clip]
        except Rejected as exc:
            sys.exit(f"Stopped at HTTP {exc.status}")
        score=errors(row["reference"]," ".join(texts))
        values=[len(clip),texts.count(""),score["errors"],score["words"]]
        totals=[a+b for a,b in zip(totals,values)]
        print("clip",i+1,values,round(time.monotonic()-start,3),flush=True)
    print("requests empty edits words",totals)


if __name__=="__main__":
    run()
