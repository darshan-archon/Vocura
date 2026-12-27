"""Three isolated synthetic booking/rescheduling pairs, one or two waves."""
import concurrent.futures,os,sys,subprocess,time,threading

_output_lock=threading.Lock()


def report(*args,**kwargs):
    # Each reader thread owns one entire line, including on Windows.
    with _output_lock:
        print(*args,**kwargs)
from datetime import datetime
import worker_trial as lab


def trial(language,wave):
    ix=["en","hi","mix"].index(language)
    phone=f"987620{wave:02d}0{ix}"
    prefix=f"trial {language} {wave}"
    seed="""import httpx,os,sys
r=httpx.post('http://hospital:8100/api/v1/patients',
    headers={'Authorization':'Bearer '+os.environ['HOSPITAL_API_KEY']},
    json={'full_name':'Test Visitor','phone':sys.argv[1],'date_of_birth':'1985-04-02','language':sys.argv[2]})
r.raise_for_status()"""
    subprocess.run(["docker","exec",lab.NAME+"-api-1","python","-c",seed,phone,"en" if ix==0 else "hi"],capture_output=True,check=True)
    marks={}
    expected={}
    closed=set()
    with subprocess.Popen(["docker","exec","-e","PYTHONPATH=/app:/browser:/tests",lab.NAME+"-voice-1",
         "python","-Bu","/browser/visit_pair.py",language,str(wave)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8") as proc:
        for s in proc.stdout:
            f=s.split()
            if not f or f[0] not in ("book","move","failure"):
                continue
            if f[1]=="expected":
                expected[f[0]]=datetime.fromisoformat(f[2])
                continue
            if f[1]=="committed":
                marks[f[0]]=datetime.fromisoformat(f[2])
                report(prefix,f[0],"committed",flush=True)
            else:
                report(prefix,s.strip(),flush=True)
            if f[1]=="closed":
                closed.add(f[0])
        finished=proc.wait()==0 and len(closed)==2
    check="""import psycopg,sys
from datetime import datetime
with psycopg.connect(dbname='hospital') as db:
 rows=db.execute('select s.starts,s.status,a.status from appointments a join slots s on a.slot_id=s.id join patients p on a.patient_id=p.id where p.phone=%s',(sys.argv[1],)).fetchall()
 if not rows:
    print("absent")
 elif len(rows)!=1 or rows[0][1:]!=("booked","booked"):
    print("unexpected_count_or_state")
 else:
    actual=rows[0][0]
    def same(value):
        if not value: return False
        t=datetime.fromisoformat(value)
        return actual==(t if actual.tzinfo else t.replace(tzinfo=None))
    print("moved" if same(sys.argv[3]) else "original" if same(sys.argv[2]) else "unexpected_time")
"""
    result=subprocess.run(["docker","exec",lab.NAME+"-api-1","python","-c",check,phone,
                           *(expected[op].isoformat() if op in expected else "" for op in ("book","move"))],
                          capture_output=True,text=True)
    label=result.stdout.strip() if result.returncode==0 else "unavailable"
    if label not in {"absent","original","moved","unexpected_time","unexpected_count_or_state"}:
        label="unavailable"
    report(prefix,"hospital",label,flush=True)
    ok=(finished and label=="moved" and marks==expected and len(marks)==2 and marks["move"]!=marks["book"])
    report(prefix,"database",ok,flush=True)
    return ok


if __name__=="__main__":
    groq_local=sys.argv[1:2]==["--groq-local"]
    offline=sys.argv[1:2]==["--offline"] or groq_local
    if groq_local and not os.getenv("GROQ_API_KEY"):
        sys.exit("Local recognition with live dialogue requires GROQ_API_KEY")
    if offline and (not __debug__ or sys.argv[2:] not in (["1"],["2"])):
        sys.exit("Use --offline or --groq-local with 1 or 2 waves")
    if not offline and (not __debug__ or sys.argv[1:2]!=["--free-demo"] or sys.argv[2:] not in (["1"],["2"])
            or not all(os.getenv(k) for k in ("SARVAM_API_KEY","GROQ_API_KEY"))):
        sys.exit("Explicit free demo required")
    lab.CMD[-2:-2]=["-f","compose.demo-no-sms.yaml"]
    if not offline:
        lab.CMD[-2:-2]=["-f","compose.groq-demo.yaml"]
    else:
        lab.ENV["LOCAL_HINDI_MODEL"]="indic"
        if os.getenv("VOCURA_PASSIVE_THREADS")=="1" and os.getenv("VOCURA_DECODER_THREADS")!="1":
            lab.OVERLAY=lab.OVERLAY.replace('MKL_NUM_THREADS: "1"',
                'MKL_NUM_THREADS: "1"\n      OMP_WAIT_POLICY: PASSIVE\n      OPENBLAS_NUM_THREADS: "1"')
            print("trial passive thread wait",flush=True)
        if os.getenv("VOCURA_DECODER_THREADS")=="1":
            lab.OVERLAY=lab.OVERLAY.replace('VOCURA_DECODER_THREADS: "2"',
                'VOCURA_DECODER_THREADS: "1"\n      OMP_NUM_THREADS: "1"\n      OPENBLAS_NUM_THREADS: "1"')
            print("trial local speech single thread per session",flush=True)
        for key in list(lab.ENV):
            if "SARVAM" in key or "FREE_STT_KEY" in key or ("GROQ" in key and not (groq_local and key=="GROQ_API_KEY")):
                del lab.ENV[key]
        if groq_local:
            lab.CMD[-2:-2]=["-f","compose.groq-demo.yaml"]
            lab.OVERLAY=lab.OVERLAY.replace('VOCURA_GROQ_ENABLED: "false"', 'VOCURA_GROQ_ENABLED: "true"')
            print("groq live requested, local speech only",flush=True)
        else:
            print("groq offline, local speech only",flush=True)
    lab.OVERLAY=lab.OVERLAY.replace('DEV_NO_PASSWORD: "0"','DEV_NO_PASSWORD: "1"\n      VOCURA_ENV: development').replace(
        "image: vocura-hospital:latest","image: vocura-hospital:latest\n    environment:\n      VOCURA_ENV: development")
    if not offline:
        lab.OVERLAY=lab.OVERLAY.replace(
        'VOCURA_GROQ_ENABLED: "false"', 'VOCURA_GROQ_ENABLED: "true"').replace(
        "STT_PROVIDER: local","STT_PROVIDER: sarvam\n      SARVAM_API_KEY: ${SARVAM_API_KEY:?}\n      SARVAM_API_KEY_2: ${SARVAM_API_KEY_2:-}")
    if not offline and os.getenv("VOCURA_LAB_GROQ_COOLDOWN")=="1":
        lab.OVERLAY=lab.OVERLAY.replace('VOCURA_GROQ_ENABLED: "true"', 'VOCURA_GROQ_ENABLED: "false"')
        print("groq cooldown, local dialogue only",flush=True)
    try:
        lab.compose("up","-d","--no-build","--pull","never","--wait","--wait-timeout","150","voice")
        time.sleep(5)
        all_pairs=[]
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for wave in range(1,int(sys.argv[2])+1):
                results=list(pool.map(trial,("en","hi","mix"),[wave]*3))
                print("completed",wave,results,flush=True)
                all_pairs.extend(results)
                # Keep measuring independent synthetic callers after a failed
                # pair offline. Still stop provider-backed runs to limit spend.
                if not all(results) and (not offline or groq_local):
                    break
        lab.compose("exec","-T","api","python","-c","""import psycopg
with psycopg.connect() as db:
 print('timing handoffs',db.execute('select count(*) from handoffs').fetchone()[0])
 print('groq',db.execute('select model,outcome,simulated,count(*) from groq_attempts group by 1,2,3').fetchall())
 for i,ms,d in db.execute('select dense_rank() over(order by call_id),ms,dialogue from turns order by call_id,at'):
    if d.get("farewell"):
        print("timing closing",i,ms,"visit" if d.get("visit_closing") else "normal",d.get("playback"))
    if d.get("media"):
        print("timing media",i,ms,{key:d["media"].get(key) for key in
              ("stt_ms","heard_ms","vad_ms","endpoint_ms","turn_ms","send_ms","first_pcm_ms","playout_ms")})
    if d.get("wording_ms") is not None:
        print("timing wording",i,ms,d.get("wording_ms"))
    if ms>800:
        print("timing spans",i,ms,[(s["name"],s["offset_ms"],s["ms"]) for s in d.get("runtime",{}).get("spans",[])])
    print('timing',i,ms,d.get('channel'),d.get('runtime',{}).get('spent',{}).get('model'),d.get('provider'),d.get('screened_by'),d.get('language'),(d.get('decision') or {}).get('origin'),d.get('playback'))
""")
        print("pairs",sum(all_pairs),len(all_pairs),flush=True)
        if not all(all_pairs):
            sys.exit(1)
    finally:
        lab.compose("down","--timeout","8",check=False)
