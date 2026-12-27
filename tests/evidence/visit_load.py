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
    closed=set()
    with subprocess.Popen(["docker","exec","-e","PYTHONPATH=/app:/browser:/tests",lab.NAME+"-voice-1",
         "python","-Bu","/browser/visit_pair.py",language,str(wave)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf8") as proc:
        for s in proc.stdout:
            f=s.split()
            if not f or f[0] not in ("book","move","failure"):
                continue
            if f[1]=="committed":
                marks[f[0]]=datetime.fromisoformat(f[2])
                report(prefix,f[0],"committed",flush=True)
            else:
                report(prefix,s.strip(),flush=True)
            if f[1]=="closed":
                closed.add(f[0])
        if proc.wait()!=0 or len(closed)!=2:
            return False
    check="""import psycopg,sys
from datetime import datetime
with psycopg.connect(dbname='hospital') as db:
 rows=db.execute('select s.starts,s.status,a.status from appointments a join slots s on a.slot_id=s.id join patients p on a.patient_id=p.id where p.phone=%s',(sys.argv[1],)).fetchall()
 assert len(rows)==1 and rows[0][1:]==('booked','booked'), 'count'
 t=datetime.fromisoformat(sys.argv[2])
 actual=rows[0][0]
 assert actual==(t if actual.tzinfo else t.replace(tzinfo=None)), 'time'
"""
    result=subprocess.run(["docker","exec",lab.NAME+"-api-1","python","-c",check,phone,marks["move"].isoformat()],capture_output=True)
    ok=result.returncode==0 and marks["move"]!=marks["book"]
    report(prefix,"database",ok,flush=True)
    return ok


if __name__=="__main__":
    offline=sys.argv[1:2]==["--offline"]
    if offline and (not __debug__ or sys.argv[2:] not in (["1"],["2"])):
        sys.exit("Use --offline 1 or --offline 2")
    if not offline and (not __debug__ or sys.argv[1:2]!=["--free-demo"] or sys.argv[2:] not in (["1"],["2"])
            or not all(os.getenv(k) for k in ("SARVAM_API_KEY","GROQ_API_KEY"))):
        sys.exit("Explicit free demo required")
    lab.CMD[-2:-2]=["-f","compose.demo-no-sms.yaml"]
    if not offline:
        lab.CMD[-2:-2]=["-f","compose.groq-demo.yaml"]
    else:
        lab.ENV["LOCAL_HINDI_MODEL"]="indic"
        for key in list(lab.ENV):
            if "GROQ" in key or "SARVAM" in key:
                del lab.ENV[key]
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
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for wave in range(1,int(sys.argv[2])+1):
                results=list(pool.map(trial,("en","hi","mix"),[wave]*3))
                print("completed",wave,results,flush=True)
                if not all(results):
                    break
        lab.compose("exec","-T","api","python","-c","""import psycopg
with psycopg.connect() as db:
 print('timing handoffs',db.execute('select count(*) from handoffs').fetchone()[0])
 print('groq',db.execute('select model,outcome,simulated,count(*) from groq_attempts group by 1,2,3').fetchall())
 for i,ms,d in db.execute('select dense_rank() over(order by call_id),ms,dialogue from turns order by call_id,at'):
    if d.get("media"):
        print("timing media",i,ms,{key:d["media"].get(key) for key in
              ("stt_ms","heard_ms","vad_ms","endpoint_ms","turn_ms","send_ms","first_pcm_ms","playout_ms")})
    if d.get("wording_ms") is not None:
        print("timing wording",i,ms,d.get("wording_ms"))
    if ms>800:
        print("timing spans",i,ms,[(s["name"],s["offset_ms"],s["ms"]) for s in d.get("runtime",{}).get("spans",[])])
    print('timing',i,ms,d.get('channel'),d.get('runtime',{}).get('spent',{}).get('model'),d.get('provider'),d.get('screened_by'),d.get('language'),(d.get('decision') or {}).get('origin'),d.get('playback'))
""")
        if not all(results):
            sys.exit(1)
    finally:
        lab.compose("down","--timeout","8",check=False)
