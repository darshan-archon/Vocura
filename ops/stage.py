"""Portable, synthetic-only stage. Never read .env or alter the live project."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / ".runtime" / "field-stage"
SERVICES = {"api":"services/api","voice":"services/voice","hospital":"services/hospital","web":"apps/web"}
ENV = {k:v for k,v in os.environ.items() if k.upper() in {
    "PATH","HOME","USERPROFILE","TEMP","TMP","SYSTEMROOT","LOCALAPPDATA","APPDATA","PROGRAMFILES",
    "PROGRAMDATA","WINDIR","COMSPEC","PATHEXT","XDG_RUNTIME_DIR","DOCKER_CONFIG"}}
ENV["COMPOSE_DISABLE_ENV_FILE"]="1"


def run(*args,capture=False,data=None):
    r=subprocess.run(args,env=ENV,cwd=ROOT,text=True,input=data,encoding="utf8",check=True,
                     stdout=subprocess.PIPE if capture else None)
    if capture:
        return r.stdout.strip()


def private(path,data):
    with os.fdopen(os.open(path,os.O_EXCL|os.O_CREAT|os.O_WRONLY,0o600),"w",newline="\n") as f:
        f.write(data)


def init(ip,port):
    addr=ipaddress.IPv4Address(ip)
    if not addr.is_private or addr.is_unspecified or addr.is_multicast or not 1<=port<=65535:
        raise SystemExit("Supply private media IPv4 and local inference port")
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    run("git","check-ignore","-q",".runtime/field-stage/stage.env")
    cfg={k:secrets.token_hex(32) for k in ("POSTGRES_PASSWORD","VOCURA_DB_PASSWORD",
        "HOSPITAL_DB_PASSWORD","SERVICE_TOKEN","RECEPTION_PASSWORD","SUPERVISOR_PASSWORD",
        "LIVEKIT_API_SECRET","RESUME_KEY","HOSPITAL_API_KEY")}
    cfg.update(VOCURA_MEDIA_IP=str(addr),LIVEKIT_API_KEY="stage"+secrets.token_hex(6),
               RECEPTION_LOGIN="stage.desk",SUPERVISOR_LOGIN="stage.lead",MAX_ACTIVE_CALLS="1",
               VOCURA_CONVERSATION_ENGINE="contextual",VOCURA_MODEL="qwen2.5:3b",
               PUBLIC_LIVEKIT_URL="ws://127.0.0.1:27880",LOCAL_HINDI_MODEL="indic",
               OLLAMA_URL=f"http://host.docker.internal:{port}",VOCURA_AUDIO_CHECKS="1")
    private(BASE/"seal",secrets.token_hex(32)+"\n")
    private(BASE/"stage.env","".join(k+"="+v+"\n" for k,v in cfg.items()))


def compose(rid,*args,capture=False):
    if not re.fullmatch("[0-9a-f]{64}",rid):
        raise SystemExit("Supply full release ID")
    ENV.update(VOCURA_RELEASE_ID=rid,STAGE_KEY_PATH=(BASE/"seal").as_posix())
    return run("docker","compose","--env-file",str(BASE/"stage.env"),"-p","vocura-field-stage",
               "-f","compose.yaml","-f","compose.stage.yaml",*args,capture=capture)


def check(rid):
    cfg=json.loads(compose(rid,"config","--format","json",capture=True))["services"]
    api=cfg["api"]["environment"]
    voice=cfg["voice"]["environment"]
    credentials=[api[k] for k in ("SERVICE_TOKEN","RECEPTION_PASSWORD","SUPERVISOR_PASSWORD","PGPASSWORD")]
    if (api["DEV_NO_PASSWORD"]!="0" or api["VOCURA_MODEL"]!="qwen2.5:3b" or api["VOCURA_DIALOGUE_MODEL"]
        or api["VOCURA_CONVERSATION_ENGINE"]!="contextual" or api["HOSPITAL_SYSTEM_URL"]!="http://hospital:8100"
        or voice["STT_PROVIDER"]!="local" or voice["VOCURA_FREE_STT_SECONDS"]!="0"
        or not re.fullmatch("http://host[.]docker[.]internal:[0-9]{1,5}",api["OLLAMA_URL"])
        or any(api.get(k) for k in ("PAGER_URL","REGISTRY_SMTP_HOST","LAB_STATUS_URL","BILLING_STATUS_URL"))
        or any(v for k,v in voice.items() if "KEY" in k and k!="LIVEKIT_API_KEY")
        or any(len(k)<32 for k in credentials) or len(set(credentials))!=4
        or not re.fullmatch("[0-9a-f]{64}",(BASE/"seal").read_text().strip())):
        raise SystemExit("Unsafe stage configuration")
    return cfg


def digest(files):
    h=hashlib.sha256()
    for p in sorted(files):
        h.update(p.relative_to(ROOT).as_posix().encode()+b"\0"+hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def version():
    files=[p for d in SERVICES.values() for p in (ROOT/d).rglob("*") if p.is_file()
           and not set(p.parts)&{"dist","node_modules","__pycache__",".git"}
           and p.suffix not in {".log",".pyc"} and not p.name.startswith(".env")]
    config=[ROOT/f for f in ("compose.yaml","compose.stage.yaml","ops/rtc.stage.yaml",
            "services/db/setup.sh","services/db/own.sql","services/db/sealed.sh","ops/stage.py")]
    return dict(config=digest(config),schema=digest(p for p in files if p.suffix==".sql"),
                source=digest(files),git=run("git","rev-parse","HEAD",capture=True))


def image(name):
    return run("docker","image","inspect","--format","{{.Id}}",name,capture=True)


def build(cached):
    v=version()
    v["bases"]={s:image("vocura-"+s) for s in SERVICES} if cached else {}
    v["infra"]={s:image(s) for s in ("postgres:16","livekit/livekit-server:v1.13.11")}
    rid=hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest()
    cfg=check(rid)
    path=BASE/(rid+".json")
    if not path.exists():
        for s,d in SERVICES.items():
            if not cached:
                compose(rid,"build",s)
                continue
            base="vocura-"+s
            if image(base)!=v["bases"][s]:
                raise SystemExit("Offline base image changed during build")
            steps="COPY . .\nRUN "+("npm run build" if s=="web" else "python -B -m pip check")+"\n"
            run("docker","build","--network=none","--pull=false","-t",cfg[s]["image"],
                "-f","-",d,data="FROM "+base+"\nWORKDIR /app\n"+steps)
        if version()["source"]!=v["source"]:
            raise SystemExit("Source changed during build")
        v.update(images={s:image(cfg[s]["image"]) for s in SERVICES},built=datetime.now(timezone.utc).isoformat())
        private(path,json.dumps(v,indent=2))
    print(rid)


def probe(rid):
    compose(rid,"exec","-T","api","python","-B","-c",'''
import os,httpx,runtime_trace
assert runtime_trace.RELEASE==os.environ["VOCURA_RELEASE_ID"]
for url in ("http://127.0.0.1:8000/api/health","http://hospital:8100/health","http://livekit:7880/"):
    httpx.get(url,timeout=5).raise_for_status()
models=httpx.get(os.environ["OLLAMA_URL"]+"/api/tags",timeout=5).raise_for_status().json()["models"]
print("model",next(x["digest"] for x in models if x["name"]=="qwen2.5:3b"))
print("api_source",runtime_trace.SOURCE)
''')
    compose(rid,"exec","-T","web","node","-e",
            "fetch('http://127.0.0.1:5173/api/health').then(r=>{if(!r.ok)process.exit(1)})")
    compose(rid,"exec","-T","backup","bash","/setup/sealed.sh","health")
    print("Release",rid)


def activate(rid,rollback):
    cfg=check(rid)
    manifest=json.loads((BASE/(rid+".json")).read_text())
    now=version()
    if any(now[k]!=manifest[k] for k in ("schema","config")):
        raise SystemExit("Configuration or schema changed, manual review required")
    for s,i in manifest["images"].items():
        if image(cfg[s]["image"])!=i:
            raise SystemExit("Release image mismatch")
    if any(image(s)!=i for s,i in manifest["infra"].items()):
        raise SystemExit("Infrastructure image mismatch")
    compose(rid,"up","-d","--pull","never","--no-build","--wait","--wait-timeout","240",
            "web","voice","backup")
    probe(rid)
    with (BASE/"history.jsonl").open("a") as f:
        print(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),release=rid,rollback=rollback)),file=f)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["init","build","check","up","rollback","probe","restore-test","down"])
    parser.add_argument("--ip")
    parser.add_argument("--port",type=int,default=11434)
    parser.add_argument("--cached",action="store_true")
    parser.add_argument("--release",default="")
    a=parser.parse_args()
    if a.action=="init":
        init(a.ip,a.port)
    elif a.action=="build":
        build(a.cached)
    elif a.action=="check":
        check("0"*64)
        print("Synthetic configuration validated")
    elif a.action in {"up","rollback"}:
        activate(a.release,a.action=="rollback")
    elif a.action=="probe":
        probe(a.release)
    elif a.action=="restore-test":
        compose(a.release,"exec","-T","backup","bash","/setup/sealed.sh","verify")
    else:
        compose(a.release,"down")
