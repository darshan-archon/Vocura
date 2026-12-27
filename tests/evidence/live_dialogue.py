"""Explicit opt-in. Three synthetic public-information calls max per launch.
VOCURA_ASSEMBLED=1 opts in to a public DataHive greeting and Groq synthetic caller. No real identities or production database.
"""
import os, sys, subprocess, concurrent.futures, time
import threading
import worker_trial as lab

# The caller generator shares the account with the receptionist. Space
# synthetic questions before sending audio, outside measured response time.
_generation_lock=threading.Lock()
_next_question=0.0


def pace_generator():
    global _next_question
    with _generation_lock:
        now=time.monotonic()
        due=max(now,_next_question)
        _next_question=due+5
    time.sleep(due-now)

# Pinned first successful improvised questions for a paired regression run.
REPLAY={"en":["Where is the hospital canteen located?","Is there a parking lot nearby?","Where can I find the pharmacy?","Is there a wheelchair accessible entrance?"],"hi":["फ़ार्मेसी कहाँ है?","टॉयलेट कहाँ है?","पार्किंग स्थल कहाँ है?","क्लिनिक का पता क्या है?"],"mix":["पार्किंग कहाँ है?","टॉयलेट कहाँ है?","कौनसी कैफे है?","सार्वजनिक लिफ्ट कहाँ है?"]}


def assembled(lang):
    import json,re,urllib.request
    language={"en":"English","hi":"simple Hindi using only Devanagari",
        "mix":"casual Hinglish. Write English words phonetically in Devanagari, for example टाइमिंग. No Latin letters."}[lang]
    start={"en":"canteen","hi":"pharmacy","mix":"parking"}[lang]
    topics=["ask about the location of "+start,"ask a related practical followup","switch to "+("pharmacy" if lang!="hi" else "parking"),"return to the first subject by name"]
    words=[]
    with subprocess.Popen(["docker","exec","-i","-e","VOCURA_ASSEMBLED=1","-e","PYTHONPATH=/app:/browser:/tests",
         lab.NAME+"-voice-1","python","-Bu","/browser/live_dialogue.py",lang],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
         stderr=subprocess.DEVNULL,text=True,encoding="utf8") as proc:
        closed=False
        for line in proc.stdout:
            if line.startswith(("greeting ","caller ","sample ","closed ")):
                print(lang,line.strip(),flush=True)
                closed |= line.startswith("closed ")
            if not line.startswith("ask "):
                continue
            tags=line.strip()[3:].strip()
            if len(words)>=4 or not re.fullmatch("[a-z,]*",tags):
                return False
            if os.getenv("VOCURA_REPLAY")=="1":
                q=REPLAY[lang][len(words)]
                words.append(q)
                proc.stdin.write(q+"\n")
                proc.stdin.flush()
                continue
            prompt=f"You are a visitor calling a hospital. Output just one short natural spoken question in {language}. Goal: {topics[len(words)]}. Previous questions: {words}. Staff just answered about: {tags}. Ask about public facilities only. Use at most ten words. No names, digits, patient details, medical questions, labels, or quotes."
            payload={"model":"openai/gpt-oss-20b","messages":[{"role":"user","content":prompt}],
                     "temperature":0.65,"reasoning_effort":"low","max_completion_tokens":450}
            try:
                pace_generator()
                req=urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",data=json.dumps(payload).encode(),
                    headers={"User-Agent":"VocuraDemo/1.0","Content-Type":"application/json","Authorization":"Bearer "+os.environ["GROQ_API_KEY"]})
                with urllib.request.urlopen(req,timeout=10) as res:
                    q=json.load(res)["choices"][0]["message"]["content"].strip().strip('"')
                if not re.fullmatch(r"[A-Za-zऀ-ॿ ’',.?!।-]{4,120}",q) or any(c.isdigit() for c in q) or (lang!="en" and re.search("[A-Za-z]",q)):
                    raise ValueError("script")
            except Exception as exc:
                print(lang,"generator",type(exc).__name__,getattr(exc,"code",""),flush=True)
                proc.stdin.close()
                return False
            words.append(q)
            proc.stdin.write(q+"\n")
            proc.stdin.flush()
        return proc.wait()==0 and closed and len(words)==4


if __name__ == "__main__":
    langs=sys.argv[2:]
    if not __debug__ or not 1<=len(langs)<=3 or not set(langs)<={"en","hi","mix"}:
        sys.exit("Expected one to three lab languages")
    if sys.argv[1:2]==["--offline"]:
        for key in list(lab.ENV):
            if any(token in key for token in ("SARVAM","FREE_STT_KEY","GROQ")):
                del lab.ENV[key]
        lab.ENV["LOCAL_HINDI_MODEL"]="indic"
        if os.getenv("VOCURA_DECODER_THREADS")=="1":
            lab.OVERLAY=lab.OVERLAY.replace('VOCURA_DECODER_THREADS: "2"',
                'VOCURA_DECODER_THREADS: "1"\n      OMP_NUM_THREADS: "1"\n      OPENBLAS_NUM_THREADS: "1"')
        os.environ.update(VOCURA_ASSEMBLED="1",VOCURA_IMPROVISE="1")
    elif sys.argv[1:2]==["--free-demo"] and all(os.getenv(k) for k in ("SARVAM_API_KEY","GROQ_API_KEY")):
        lab.CMD[-2:-2]=["-f","compose.groq-demo.yaml"]
        lab.OVERLAY=lab.OVERLAY.replace('VOCURA_GROQ_ENABLED: "false"', 'VOCURA_GROQ_ENABLED: "true"').replace(
            "STT_PROVIDER: local","STT_PROVIDER: sarvam\n      SARVAM_API_KEY: ${SARVAM_API_KEY:?}\n      SARVAM_API_KEY_2: ${SARVAM_API_KEY_2:-}")
    else:
        sys.exit("Use --offline or --free-demo with configured keys")
    lab.OVERLAY=lab.OVERLAY.replace(
        'VOCURA_VOICE_IDLE: "3"',f'VOCURA_VOICE_IDLE: "{len(langs)}"')
    # Use the local caller model to keep Groq quota for reception. A
    # recorded greeting and verified disconnect still bookend this run.
    local_caller=os.getenv("VOCURA_IMPROVISE")=="1"
    hybrid=os.getenv("VOCURA_ASSEMBLED")=="1"
    waves=os.getenv("VOCURA_DIALOGUE_WAVES","1")
    if waves not in ("1","2","3") or (waves!="1" and not (local_caller and hybrid)):
        sys.exit("Multiple waves require an assembled local test caller, up to three waves")
    replay=os.getenv("VOCURA_REPLAY_FAILURES")=="1"
    if replay and sys.argv[1:2]!=["--offline"]:
        sys.exit("Pinned failure replay is local only")
    def run(lang):
        task=subprocess.run(["docker","exec","-e","VOCURA_REPLAY_FAILURES="+str(int(replay and wave==1)),
            "-e",f"VOCURA_LAB_WAVE={wave}","-e","VOCURA_IMPROVISE="+str(int(local_caller)),
            "-e","VOCURA_ASSEMBLED="+str(int(hybrid)),"-e","PYTHONPATH=/app:/browser:/tests",lab.NAME+"-voice-1",
            "python","-Bu","/browser/live_dialogue.py",lang],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=250 if hybrid else 170)
        for line in task.stdout.decode("utf8","replace").splitlines():
            if line.startswith(("sample ","caller ","greeting ","closed ")):
                print(lang,line,flush=True)
        if task.returncode:
            for code in ("ConnectError","Timeout","ValueError","AssertionError","HTTPStatusError","JSONDecodeError","KeyError"):
                if code.encode() in task.stderr:
                    print(lang,code,flush=True)
                    break
            else:
                print(lang,"unclassified_failure",task.returncode,flush=True)
        return task.returncode==0
    try:
        lab.compose("up","-d","--no-build","--pull","never","--wait","--wait-timeout","130","voice")
        time.sleep(4)
        with concurrent.futures.ThreadPoolExecutor(len(langs)) as pool:
            ok=[]
            started=time.monotonic()
            for wave in range(1,int(waves)+1):
                result=list(pool.map(assembled if hybrid and not local_caller else run,langs))
                ok.extend(result)
                print("completed wave",wave,result,round(time.monotonic()-started,1),flush=True)
        print("completed",ok,flush=True)
        lab.compose("exec","-T","api","python","-c","""import psycopg
with psycopg.connect() as db:
 print("timing handoffs",db.execute("select count(*) from handoffs").fetchone()[0])
 for row in db.execute('select model,outcome,duration_ms,simulated from groq_attempts order by started'):
    print('groq',*row)
 for i,ms,d in db.execute('select dense_rank() over(order by call_id),ms,dialogue from turns order by call_id,at'):
    m=d.get('media') or {}
    print('timing',i,ms,d.get('runtime',{}).get('spent',{}).get('model'),d.get('provider'),d.get('screened_by'),*[m.get(k) for k in ('heard_ms','turn_ms','first_pcm_ms','playout_ms')],d.get('language'),(d.get('decision') or {}).get('origin'),(d.get('delivery') or {}).get('route'),d.get('playback'))
""")
        if not all(ok): sys.exit(1)
    finally:
        lab.compose("down","--timeout","8",check=False)
