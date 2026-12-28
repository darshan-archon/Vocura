"""Conservative development suggestions only. Never change containers or .env."""
import argparse
import json
from diagnose import observe

def suggest(data, requested="auto"):
    raw=(data.get("docker_cpus_bytes") or "").split()
    cpu,mem=(map(int,raw) if len(raw)==2 and all(i.isdigit() for i in raw) else (0,0))
    avail=(data.get("OperatingSystem",{}).get("FreePhysicalMemory") or
           data.get("memory_kib",{}).get("MemAvailable") or 0)*1024
    # A trial needs space for the preloaded worker and a second job process
    # plus the host model, OS and DB. No inferred multi-call capacity.
    ready=min(cpu,data.get("logical") or 0)>=4 and mem>=6*2**30 and avail>=8*2**30
    profile=("trial" if ready else "light") if requested=="auto" else requested
    return dict(profile=profile,known_headroom=bool(ready),override=requested!="auto",
                start_with="synthetic voice smoke" if profile=="trial" else "isolated text tests",
                compose=dict(MODEL_CONCURRENCY=1,MAX_ACTIVE_CALLS=1,VOCURA_VOICE_IDLE=1,
                    MODEL_QUEUE_LIMIT=16 if profile=="trial" else 4,
                    VOCURA_DECODER_THREADS=4 if profile=="trial" else 2),
                ollama=dict(OLLAMA_NUM_PARALLEL=1,OLLAMA_MAX_LOADED_MODELS=1,OLLAMA_CONTEXT_LENGTH=4096),
                note="Advisory heuristics only. Check running workloads and benchmark before raising limits.")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--profile",choices=["auto","light","trial"],default="auto")
    opt=p.parse_args()
    print(json.dumps(suggest(observe(),opt.profile),indent=2))
