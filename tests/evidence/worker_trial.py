"""Disposable local worker test, no published ports or cloud credentials."""
import os, secrets, subprocess, sys, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parents[2]
NAME="voc-worker-trial-"+secrets.token_hex(5)
ENV=dict(os.environ,VOCURA_MEDIA_IP="127.0.0.1",VOCURA_TEST_SECRET=secrets.token_hex(30),
         VOCURA_OFFLINE_VOICE_IMAGE="vocura-voice:latest")
LAYERS=["recovery","offline","direct","recorded"]
CMD=["docker","compose","--env-file",os.devnull,"-p",NAME,*(arg for name in LAYERS for arg in
    ("-f",f"tests/browser/{name}.compose.yaml")),"-f","-"]
OVERLAY="""services:
  livekit:
    ports: !reset []
    command: ["--config","/rtc.yaml","--bind","0.0.0.0"]
  hospital:
    image: vocura-hospital:latest
  api:
    image: vocura-api:latest
    environment:
      DEV_NO_PASSWORD: "0"
      VOCURA_CONTROL: "on"
      VOCURA_CONVERSATION_ENGINE: unified
      VOCURA_LISTEN: model
      VOCURA_SPEAK: model
      VOCURA_MODEL: qwen2.5:3b
      MODEL_CONCURRENCY: "2"
      VOCURA_GROQ_ENABLED: "false"
      VOCURA_SECOND_LOOK: "on"
      VOCURA_WARM: "0"
  voice:
    network_mode: !reset null
    environment:
      LIVEKIT_URL: ws://livekit:7880
      STT_PROVIDER: local
      VOCURA_LOCAL_HINGLISH: "1"
      VOCURA_DECODER_THREADS: "2"
      VOCURA_VOICE_IDLE: "3"
      MKL_NUM_THREADS: "1"
      NUMEXPR_NUM_THREADS: "1"
"""
def compose(*args,check=True):
    subprocess.run(CMD+list(args),env=ENV,cwd=ROOT,input=OVERLAY,text=True,check=check,timeout=240)

def trial(name):
    if name.startswith("load-"):
        _, lang, wave = name.split("-")
        args=["load_book.py",lang,wave]
    else:
        args={"hi":["dialogue_calls.py","hi"],"en":["dialogue_calls.py","en"],
          "recovery":["dialogue_calls.py","recovery"],"review":["recorded_turns.py","review","ASI"],
          "booking":["recorded_turns.py","booking","RRBI"]}[name]
    proc=subprocess.Popen(["docker","exec","-e","PYTHONPATH=/app:/browser:/tests",NAME+"-voice-1",
        "python","-Bu","/browser/"+args[0],*args[1:]],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    for raw in proc.stdout:
        line=raw.decode("utf8","replace").strip()
        if line.startswith(("Only ", "Use only", "Use the", "Usage:", "ImportError:", "FileNotFoundError:", "TypeError:", "AttributeError:", "OSError:", "Error response", "PermissionError:", "ConnectionError:")):
            print(name,line.replace(ENV["VOCURA_TEST_SECRET"],"[fixture]")[:140],flush=True)
        if line.startswith(("Testing","matched","first audio","preference","PASS","AssertionError","TimeoutError","RuntimeError","ValueError","KeyError","ModuleNotFoundError","httpx.")):
            print(name,line[:160],flush=True)
    rc=proc.wait()
    if rc:
        print(name,"exit",rc, line.split(":")[0][:55] if "line" in locals() else "no output",flush=True)
    return rc==0

if __name__=="__main__":
    try:
        compose("up","-d","--no-build","--pull","never","--wait","--wait-timeout","180","voice")
        time.sleep(5)
        with ThreadPoolExecutor(3) as pool:
            if sys.argv[1:]==["load"]:
                passed=[]
                for wave in (1,2):
                    passed.extend(pool.map(trial,[f"load-{lang}-{wave}" for lang in ("en","hi","mix")]))
                    if not any(passed): break
            else:
                passed=list(pool.map(trial,sys.argv[1:] or ["en","hi","review"]))
        print("passed",passed,flush=True)
        if not all(passed): raise SystemExit(1)
    finally:
        for svc in ("api","voice"):
            result=subprocess.run(["docker","logs","--tail","100",NAME+"-"+svc+"-1"],
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            for line in result.stdout.decode("utf8","replace").splitlines():
                if line.startswith(("RuntimeError:", "ValueError:", "KeyError:", "ImportError:", "ModuleNotFoundError:", "psycopg.", "AssertionError:")):
                    print(line.replace(ENV["VOCURA_TEST_SECRET"],"[fixture]")[:190],flush=True)
        compose("down","--timeout","8",check=False)
