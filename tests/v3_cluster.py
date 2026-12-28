"""Isolated synthetic cluster. No compose, no application volumes or published ports."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
import subprocess
import sys
import threading
import time

import v3_lab as lab

LAB = lab.LAB
ROOT = lab.ROOT
TEST = ROOT/"tests"
dock = lab.docker


def boot(stack, mode):
    live = mode == "live"
    if live and not (os.getenv("VOCURA_GROQ_LIVE_TEST") == "1" and os.getenv("VOCURA_GROQ_EGRESS_APPROVED")=="1" and os.getenv("GROQ_API_KEY")
                     and os.getenv("VOCURA_ROTATED_TEST_KEY") == "1"
                     and os.getenv("GROQ_MODEL") and os.getenv("VOCURA_GROQ_MAX_MICRO_USD")
                     and os.getenv("VOCURA_GROQ_RESERVE_MICRO_USD")):
        raise SystemExit("NOT RUN: rotated environment, explicit opt-in, model and budget required")
    secret_key = os.environ.pop("GROQ_API_KEY", None)
    dock("network","create","--internal",LAB)
    stack.callback(dock,"network","rm",LAB)
    if live:
        dock("network","create",LAB+"-wan")
        stack.callback(dock,"network","rm",LAB+"-wan")
    def add(name, alias, *args, port=None, secret=None):
        container = LAB+"-"+name
        cmd = ["run","--pull=never","--rm","--name",container,"--network",LAB,"--network-alias",alias]
        if secret:
            # No credentials in docker inspect, argv, files, inherited subprocess env or logs.
            proc = subprocess.Popen(["docker",*cmd,"-i","--network",LAB+"-wan",*args],
                stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                env={k:v for k,v in os.environ.items() if k!="GROQ_API_KEY"})
            proc.stdin.write(secret.encode()+b"\n")
            proc.stdin.close()
            stack.callback(proc.wait,15)
        else:
            dock(*cmd,"-d",*args,stdout=subprocess.DEVNULL)
        stack.callback(lab.stop,container)
        if port:
            lab.ready(container,"python","-c",f"import socket;socket.create_connection(('127.0.0.1',{port}),1).close()")

    add("db","db","--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",
        lab.DB,"-c","max_connections=160")
    lab.ready(LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
    db,his = lab.database(),lab.database()
    add("his","synthetic-hospital","-v",str(ROOT/"services/hospital")+":/app:ro","-w","/app",
        "-e","PGHOST=db","-e","PGUSER=postgres","-e","HOSPITAL_DB="+his,
        "-e","INTEGRATION_KEY=test-integration-key","-e","SIMULATE_DAY=0",
        lab.IMAGES["hospital"],"python","-B","-m","uvicorn","app:app","--no-access-log",
        "--host","0.0.0.0","--port","8001",port=8001)
    env = lab.FIXTURE | lab.OFFLINE | dict(PGDATABASE=db,HIS_DB=his,
        MAX_ACTIVE_CALLS=2000,MAX_CALLS_PER_MINUTE=10000,CALLS_PER_ADDRESS_PER_MINUTE=10000,
        HOSPITAL_API_URL="http://synthetic-hospital:8001",HOSPITAL_API_KEY="test-integration-key",
        VOCURA_MODEL="qwen2.5:3b", VOCURA_SPEAK="model",V3_MODE=mode)
    if mode=="distributed" and os.getenv("V3_RESTART_HOSPITAL")=="1" and os.getenv("V3_TEST_BREAKER")=="1":
        env["V3_TEST_BREAKER"]="1"
    for replica in (["api","api-b"] if mode=="distributed" else ["api"]):
        settings = env | dict(REPLICA=replica, VOCURA_GROQ_MAX_MICRO_USD="4000",
               VOCURA_GROQ_RESERVE_MICRO_USD="1000", VOCURA_GROQ_REQUEST_LIMIT=4,
               VOCURA_GROQ_RPM=4, VOCURA_GROQ_CONCURRENCY=1)
        if live:
            settings.update(VOCURA_GROQ_ENABLED="true",VOCURA_ROTATED_TEST_KEY="1",VOCURA_GROQ_EGRESS_APPROVED="1",VOCURA_LISTEN="model",VOCURA_SECOND_LOOK="on",
                OLLAMA_URL="http://host.docker.internal:11434")
            for k in ("GROQ_MODEL","VOCURA_GROQ_MAX_MICRO_USD","VOCURA_GROQ_RESERVE_MICRO_USD"):
                settings[k]=os.environ[k]
        add(replica,replica,"-v",str(ROOT/"services/api")+":/app:ro","-w","/app",
            "-v",str(TEST/"v3_replica.py")+":/lab_server.py:ro","-e","PYTHONPATH=/app",
            *(part for k,v in settings.items() for part in ("-e",f"{k}={v}")),
            lab.IMAGES["api"],"python","-B","/lab_server.py",port=8000,
            secret=secret_key if live else None)
    if mode=="distributed":
        # Claim a synthetic call on two real worker processes. Leave the first
        # alive until the second has taken ownership, then kill only that lab worker.
        call=lab.query(db,"SELECT id FROM calls LIMIT 1")
        if not call:
            code="import httpx; print(httpx.post('http://api-b:8000/api/calls',json={'device':'owners'}).raise_for_status().json()['call'])"
            call=dock("exec",LAB+"-api-b","python","-c",code,capture_output=True).stdout.strip()
        base=["run","--pull=never","--rm","--network",LAB,"-w","/app","-v",
              str(ROOT/"services/voice")+":/app:ro","-v",str(TEST/"v3_worker_probe.py")+":/probe.py:ro",
              "-e","SERVICE_TOKEN="+env["SERVICE_TOKEN"],"-e","PYTHONPATH=/app","-e","STT_PROVIDER=local"]
        command=[lab.IMAGES["voice"],"python","-Bu","/probe.py",call.decode()]
        old=LAB+"-old"
        dock(*base,"--name",old,"-d",*command,"old")
        try:
            for _ in range(90):
                messages=dock("logs",old,capture_output=True).stdout.splitlines()
                if messages and messages[-1].startswith(b'{"epoch":'):
                    break
                time.sleep(.3)
            else:
                raise RuntimeError("First isolated worker did not claim")
            first=json.loads(messages[-1])["epoch"]
            second=json.loads(dock(*base,*command,"new",capture_output=True).stdout.splitlines()[-1])["epoch"]
            assert second>first
            print(json.dumps({"worker_claims":[first,second]}),flush=True)
        finally:
            dock("kill",old,stdout=subprocess.DEVNULL)
        env.update(OLD_CALL=call.decode(),OLD_EPOCH=first,NEW_EPOCH=second)
        stop = threading.Event()
        def stats():
            while not stop.is_set():
                value = subprocess.run(["docker","stats","--no-stream","--format",
                    "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",*(LAB+"-"+n for n in ("db","his","api","api-b"))],
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
                if value.returncode==0:
                    print(json.dumps({"stats":value.stdout.replace(LAB+"-","").splitlines(),"ts":time.time()}),flush=True)
                stop.wait(1)
        sampler = threading.Thread(target=stats,daemon=True)
        sampler.start()
        try:
            replay = env | {"SHORT":os.getenv("V3_SHORT","")}
            script = (TEST/"v3_cross.py").read_bytes()
            if os.getenv("V3_RESTART_HOSPITAL") != "1":
                lab.service("api",replay,"-",extra=["-i"],stdin=script)
            else:
                # A private barrier in this disposable DB avoids relying on sleep
                # to restart the simulator between lost acknowledgement and retry.
                lab.query(db,"CREATE TABLE lab_barrier(phase text primary key)")
                with ThreadPoolExecutor(1) as pool:
                    job = pool.submit(lab.service,"api",replay | {"RESTART_HIS":"1"},
                                      "-",extra=["-i"],stdin=script)
                    deadline = time.monotonic()+150
                    while lab.query(db,"SELECT phase FROM lab_barrier").strip()!=b"lost":
                        if job.done():
                            job.result()
                            raise AssertionError("Restart barrier not reached")
                        if time.monotonic()>deadline:
                            raise TimeoutError("Missing loss signal")
                        time.sleep(.5)
                    before = time.monotonic()
                    target = LAB+"-his"
                    # This exact container was created on our temporary network.
                    started = dock("inspect","-f","{{.State.StartedAt}}",target,capture_output=True).stdout
                    dock("restart","-t","3",target,stdout=subprocess.DEVNULL)
                    lab.ready(target,"python","-c","import socket; socket.create_connection(('127.0.0.1',8001),2).close()")
                    assert dock("inspect","-f","{{.State.StartedAt}}",target,capture_output=True).stdout != started
                    print(json.dumps({"hospital_restart_ready_ms":round(1000*(time.monotonic()-before))}),flush=True)
                    lab.query(db,"UPDATE lab_barrier SET phase='restarted'")
                    job.result()
        finally:
            stop.set()
            sampler.join(timeout=5)
    else:
        add("media","media","livekit/livekit-server:v1.13.11","--dev","--bind","0.0.0.0")
        source = dock("inspect","vocura-voice-1","--format",
            '{{range .Mounts}}{{if eq .Destination "/models"}}{{.Source}}{{end}}{{end}}',
            capture_output=True,text=True).stdout.strip()
        if not source:
            raise SystemExit("No local read-only speech models")
        # Workers have no key, database connection or external network.
        for i in range(2):
            dock("run","--rm","--pull=never","--network",LAB,"-v",source+":/models:ro",
                 "-v",str(ROOT/"services/voice")+":/app:ro","-w","/app",
                 "-v",str(ROOT/"services/api/general_answers.py")+":/general_answers.py:ro","-e","PYTHONPATH=/",
                 "-e","SERVICE_TOKEN="+env["SERVICE_TOKEN"],"-e","SPEECH_MODELS=/models",
                 "-e","V3_PUBLIC_MEDIA="+str(int(mode=="public-media")),
                 "-e","STT_PROVIDER=local","-e","LOCAL_HINDI_MODEL=indic","-e","HF_HUB_OFFLINE=1",
                 "-e","OMP_NUM_THREADS=2","-i",lab.IMAGES["voice"],"python","-B","-",str(i),
                 input=(TEST/"v3_media.py").read_bytes())
        evidence = lab.query(db,"""SELECT json_build_object('outcome',outcome,'model',model,'tokens',tokens)
                    FROM groq_attempts ORDER BY started""")
        print(evidence.decode())
        lab.service("api",env,"-",extra=["-i"],stdin=b"""
import psycopg, json
with psycopg.connect() as db:
    outcomes=db.execute("SELECT outcome FROM groq_attempts").fetchall()
    phases=db.execute("SELECT dialogue->>'playback' FROM turns").fetchall()
    print(json.dumps(dict(attempts=outcomes,playback=phases)))
    assert outcomes==[('answer',)]*4 and sorted(phases)==[('completed',)]*4
""")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode", choices=("distributed","media","public-media","live"))
    with ExitStack() as stack:
        boot(stack,parser.parse_args().mode)
