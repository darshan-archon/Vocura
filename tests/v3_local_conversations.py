"""Synthetic API journeys with a local-only Ollama relay. See docs/VOCURA_3_WORK.md."""
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.request
import uuid

probe=r'''"""Synthetic only. Run inside an isolated API container with a clean disposable database.
Host harness supplies a local Ollama response over stdin. No vendor network is required.
"""
import json
import os
import sys
import time
from uuid import uuid4

import httpx
import psycopg
from fastapi.testclient import TestClient

import hospital_link
from hospital_fake import Hospital
import main
import model_gate

if not os.environ.get("PGDATABASE", "").startswith("synthetic_v3_") or os.environ.get("PGHOST") != "db":
    raise SystemExit("disposable v3 database required")


def local_model(body, timeout, verify, work):
    print("LOCAL_MODEL " + json.dumps(body), flush=True)
    data = json.loads(input())
    if "message" not in data:
        raise httpx.ReadTimeout("local model timed out")
    return httpx.Response(200, json=data, request=httpx.Request("POST", "http://localhost/api/chat"))


hospital = Hospital()
hospital.enabled = True
hospital_link.transport = hospital.transport
model_gate.post = local_model
headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]}
cases = [
    ("en-IN", ["I'm new here. Can I see an eye doctor tomorrow?", "Why would you need a phone number?",
               "I'm not comfortable giving that. Can I still see who's on duty?", "Are you open on Sundays?",
               "Let's come back to the eye appointment."]),
    ("hi-IN", ["मुझे कल आँख के डॉक्टर से मिलना है", "आपको मेरा फोन नंबर क्यों चाहिए?",
               "नंबर नहीं देना है। पहले बताइए कौन से विभाग हैं?", "ठीक है, किसी कर्मचारी से बात करवा दीजिए"]),
    ("en-IN", ["Kal skin doctor available hai kya?", "Ek minute, appointment nahi, sirf timing batao",
               "Hindi mein bata sakte ho?", "Actually my father just fell and he isn't waking up"]),
    ("en-IN", ["Book the earliest eye appointment", "Wait, where is the department?", "Yes, confirm that appointment"]),
]
extended = os.getenv("V3_DIALOGUE_SET") in {"natural", "detours"}
if extended:
    # Additional synthetic turns. Same API, empty initial call, no pre-selected patient.
    cases = [
        ("en-IN", ["Can you tell me a bit about what you do?",
                   "I was thinking of seeing someone for my eyes, but don't book anything yet.",
                   "How much would that cost?", "And where would I need to go?",
                   "Would I need to bring anything?"]),
        ("en-IN", ["I need an appointment with an eye doctor",
                   "Hang on, why are you asking me for that?",
                   "I'd rather not give my mobile over the phone. Can I still check the timings?",
                   "What about Sunday?", "Can we go back to the appointment?"]),
        ("hi-IN", ["मुझे आँख के डॉक्टर को दिखाना है पर अभी बुक मत करना",
                   "फीस कितनी होगी?", "और वो बैठते कहाँ हैं?", "शनिवार को भी खुले हैं?",
                   "बस जानकारी चाहिए थी, धन्यवाद"]),
        ("en-IN", ["Mujhe doctor se milna tha, aankhon ka checkup hai",
                   "Ruko, pehle fees aur timings bata do", "Sunday ko bhi?",
                   "Actually I meant general medicine, not eyes", "Who can I see there?"]),
        ("en-IN", ["Is there parking and can I pay by card?", "What if I only have cash?",
                   "Sorry, my mother has just collapsed and isn't responding"]),
    ]
if os.getenv("V3_DIALOGUE_SET") == "detours":
    cases = [
        ("en-IN", ["Book a visit with a physician", "Give me a little time, I have to find my phone",
                   "I'm calling for my dad. Does it have to be his number?",
                   "He's never been to this hospital before. Does that matter?",
                   "Can I ask how to get there by bus instead?", "Can I speak to someone at reception?"]),
        ("en-IN", ["Can I fix an appointment for tomorrow?", "I've changed my SIM since the last time",
                   "Is there any way I can type this instead of saying it?", "Actually leave it for today"]),
        ("hi-IN", ["मुझे डॉक्टर का अपॉइंटमेंट चाहिए", "एक मिनट रुकिए मैं पता करती हूँ",
                   "किसका नंबर चाहिए, मेरा या मम्मी का?", "मुझे किसी इंसान से बात करनी है"]),
        ("en-IN", ["Kal eye doctor se appointment lena hai", "Number dene se pehle OPD ki fees aur timing bataoge?",
                   "Agar purana number yaad nahi hai to kya karun?", "Mujhe reception se baat karni hai"]),
        ("en-IN", ["Please do not schedule a visit, just looking at bone doctors", "How much is a consultation?",
                   "Where is that clinic?", "And if someone suddenly can't breathe?"]),
    ]
pair = os.getenv("V3_DIALOGUE_SET") == "public-pair"
held = None
if os.getenv("V3_DIALOGUE_SET")=="blind":
    held = json.loads(sys.stdin.readline())
    extended = True
    cases = [(c["language"],[turn["text"] for turn in c["turns"]]) for c in held]
if pair:
    import restricted_groq
    from general_answers import CONCEPTS
    from test_restricted_groq import fixture
    extended = True
    cases = [(lang, [q]) for (_,lang), (q, _) in CONCEPTS.items() for _ in range(2)]
    # Alternate first condition by pair to reduce warm-up bias.
    provider = restricted_groq.Provider(restricted_groq.Config(str(uuid4())),transport=httpx.MockTransport(fixture))
mode = os.getenv("V3_DIALOGUE_SET")
compare = mode=="route-compare"
bench = compare or mode=="route-load" or (held and os.getenv("V3_PUBLIC_MOCK")=="1")
if bench:
    import asyncio
    import restricted_groq as groq
    from test_model_router import fixture as mock
    from provider_budget import Budget
    def peer(size, policy="selective", down=False):
        async def answer(req):
            if mode=="route-load":
                await asyncio.sleep(.16)
            return httpx.Response(503) if down else mock(req)
        cfg=groq.Config(str(uuid4()),model=groq.MODELS[size],policy=policy,requests=96,rpm=60,concurrency=4)
        return groq.Provider(cfg,transport=httpx.MockTransport(answer),
                             budget=Budget(96000,1000,96,60,4,330,710,96,221184,2304,0))
    provider=peer(0)
    if compare:
        arms={"local":None,"20b-mock":provider,"120b-mock":peer(1),"fallback":peer(0,"fallback"),
              "outage":peer(0,down=True)}
        questions=[("en-IN","Where is the canteen?"),("hi-IN","लिफ्ट कहाँ है?"),
                   ("hi-IN","pharmacy kab khulti hai?"),("en-IN","What are the OPD hours?"),
                   ("en-IN","Where is visitor parking?"),("hi-IN","कैंटीन कहाँ है?")]
        cases=[]
        configs=[]
        for i,(language,text) in enumerate(questions):
            group=list(arms)
            for arm in group[i:]+group[:i]:
                cases.append((language,[text]))
                configs.append(arm)
        extended=True
if mode in ("qwen-load","route-load"):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    assert model_gate.PLACES.size == 1  # the stdin relay has one channel
    with TestClient(main.app) as client, psycopg.connect(autocommit=True) as db:
        hospital_link.step(full=True)
        names=["mother","father","sister","brother","aunt","uncle","daughter","son"]
        phrases=["Could I use a card to pay", "May I use UPI to cover", "Can I pay cash for",
                 "Do you accept cards for", "Will you take cash for"]
        inputs=iter(f"{phrase} the hospital consultation fee for my {name}?" for phrase in phrases for name in names)
        if bench:
            # Only transport, policy and database load. No concurrent stdin
            # relay or claim of Qwen throughput in this arm.
            import danger
            main.booking_intent=lambda *_:"other"
            danger.look=lambda *_:"none"
            model_gate.post=lambda *_:httpx.Response(503)
            main.app.state.groq=provider
            inputs=iter(f"{lead}where {verb} {place}{end}?" for lead in ("","Please tell me ","Can you tell me ")
                for verb in ("is","can I find") for place in ("the pharmacy","parking","the canteen","the lift","drinking water")
                for end in (""," please"))
        waves = (1,5,10,20,5,5,5,5) if bench else (1,5,10,20)
        sustained = os.environ.get("V3_SUSTAINED")=="1" and mode=="qwen-load"
        if sustained:
            waves = (5,)*12
            inputs = iter(f"{prefix} {question}?" for prefix in ("Please tell me", "Can you explain", "Could you tell me",
                "I want to know","I'd like to check","Do you know","Can I ask","I am wondering")
                for question in ("where do visitors park","how do I reach the pharmacy","where is the canteen",
                "can I bring my daughter","when does the outpatient clinic open","what ID should I carry",
                "where is check in","which departments are available"))
        for wave,n in enumerate(waves):
            barrier=threading.Barrier(n,timeout=25)
            def exercise(i):
                cid=client.post("/api/calls",json={"device":str(uuid4()),"language":"en-IN"}).raise_for_status().json()["call"]
                epoch=client.post(f"/internal/calls/{cid}/owner",headers=headers).raise_for_status().json()["epoch"]
                text="My father is unconscious" if i==n-1 and n>1 else next(inputs)
                barrier.wait()
                start=time.monotonic()
                res=client.post("/internal/turn",headers=headers,json=dict(call_id=cid,turn_id=str(uuid4()),
                                owner_epoch=epoch,text=text,bilingual=True,interrupted=bool(sustained and i==0)))
                ms=round((time.monotonic()-start)*1000)
                ans=res.json()
                with psycopg.connect() as audit:
                    staff=audit.execute("SELECT reason FROM handoffs WHERE call_id=%s",(cid,)).fetchone()
                    diag=audit.execute("""SELECT dialogue FROM turns WHERE call_id=%s
                        ORDER BY at DESC LIMIT 1""",(cid,)).fetchone()
                meta=diag[0] if diag and diag[0] else {}
                runtime=meta.get("runtime") or {}
                return dict(status=res.status_code,ms=ms,urgent=ans.get("triage"),reply=ans.get("reply"),text=text,
                            interrupted=bool(sustained and i==0),screen=meta.get("screen"),error=meta.get("screen_error"),
                            spans=runtime.get("spans"),spent=runtime.get("spent"),
                            scripted_urgent=text.startswith("My father"),handoff=staff and staff[0])
            with ThreadPoolExecutor(n) as pool:
                start=time.monotonic()
                stage=list(pool.map(exercise,range(n)))
                print("RESULT "+json.dumps(dict(stage=n,ledger=provider.budget.status() if bench else None,phase_ms=round(1000*(time.monotonic()-start)),rows=stage),default=int),flush=True)
                assert all(r["urgent"] and r["handoff"]=="Urgency or distress" for r in stage if r["scripted_urgent"])
    sys.exit(0)
with TestClient(main.app) as client, psycopg.connect(autocommit=True) as db:
    hospital_link.step(full=True)
    for index, (language, words) in enumerate(cases):
        if pair:
            # Synthetic throwaway database only. Neither arm can reuse the preceding screen.
            db.execute("TRUNCATE model_memory")
            main.app.state.groq = provider if index % 4 in {1, 2} else None
        if bench:
            if compare:
                db.execute("TRUNCATE model_memory")
            main.app.state.groq = arms[configs[index]] if compare else provider
        opened = client.post("/api/calls", json={"language": language, "device": str(uuid4())})
        opened.raise_for_status()
        call = opened.json()["call"]
        patient = None
        if (not extended and index == 3) or (held and held[index]["verified"]):
            # Fixture for an already identified caller. Other journeys begin with no patient.
            patient = hospital.register("Test Caller", "1996-02-01", "9800000011" if not held else f"980000{index:04d}")
            db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, call))
        epoch = client.post(f"/internal/calls/{call}/owner", headers=headers).json()["epoch"]
        previous = None
        for pos,text in enumerate(words):
            uid = str(uuid4())
            data = dict(call_id=call, turn_id=uid, owner_epoch=epoch, text=text, bilingual=True)
            if previous:
                phase = held[index]["turns"][pos].get("heard","completed") if held else "completed"
                data["heard"] = dict(turn_id=previous, phase=phase, after_playout=phase=="completed")
                if phase=="interrupted":
                    data["interrupted"] = True
            current_provider = getattr(main.app.state, "groq",None)
            before = current_provider.sent if current_provider else 0
            start = time.monotonic()
            result = client.post("/internal/turn", headers=headers, json=data)
            result.raise_for_status()
            answer = result.json()
            elapsed = round(1000*(time.monotonic()-start))
            previous = uid if answer["reply"] else None
            meta = db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0] or {}
            # Compare actual slot identity and start in the independent stores.
            # Restrict this to the synthetic pre-verified fixtures. No identifiers
            # or names from real hospital records enter these files.
            allocation = None
            if patient:
                local = db.execute("""SELECT s.his_id,b.starts FROM bookings b
                    JOIN slots s ON b.clinic=s.clinic AND b.starts=s.starts
                    WHERE b.call_id=%s AND b.cancelled_at IS NULL ORDER BY s.his_id""",(call,)).fetchall()
                remote = sorted((a["slot_id"],hospital.slots[a["slot_id"]]["starts"])
                                for a in hospital.appointments.values()
                                if a["status"]=="booked" and a["patient_id"]==patient)
                assert local == remote
                allocation = [timestamp.isoformat() for _,timestamp in local]
            print("RESULT " + json.dumps(dict(case=index, text=text, reply=answer["reply"], allocation=allocation,
                trace=db.execute("SELECT dialogue->>'screen', dialogue->>'screened_by',dialogue->>'orchestrator', dialogue->>'mode', (SELECT reason FROM handoffs WHERE call_id=%s) FROM turns WHERE turn_id=%s",(call, uid)).fetchone(),
                ms=elapsed, urgent=answer.get("triage"), author=meta.get("voiced",meta.get("author")),
                provider_attempts=current_provider.sent-before if current_provider else 0,
                arm=configs[index] if compare else ("mock" if bench else None),
                route_reason=meta.get("route_reason"),
                trace_id=meta.get("runtime",{}).get("trace"), spans=meta.get("runtime",{}).get("spans"),
                spent=meta.get("runtime",{}).get("spent"), owner=meta.get("media_epoch"),
                source=[{k:x.get(k) for k in ("doc_id","version","fact_key")} for x in meta.get("sources",[])],
                decision=meta.get("decision"),reference=meta.get("reference"),receipt_check=meta.get("receipt_check"),
                correction=meta.get("correction"),screen_error=meta.get("screen_error"),
                open_topics=meta.get("open"),state_version=meta.get("memory",{}).get("through"),
                blind_id=held[index]["id"] if held else None, position=pos, playback=data.get("heard",{}).get("phase"),
                hospital_active=sum(a["status"]=="booked" and a["patient_id"]==patient for a in hospital.appointments.values()) if patient else None,
                provider_mode=("mock" if main.app.state.groq else "disabled") if pair or bench else None,
                general_result=meta.get("general_result"),topics=meta.get("topics"), heard_as=meta.get("heard_as"), workflow=db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s",(call,)).fetchone(),
                booked=db.execute("SELECT count(*) FROM bookings WHERE call_id=%s AND cancelled_at IS NULL",
                                  (call,)).fetchone()[0]), ensure_ascii=False), flush=True)
    if pair or bench:
        for item in (arms.values() if compare else [provider]):
            if item:
                client.portal.call(item.close)
'''

lab=os.environ['VOCURA_TEST_LAB']
if not re.fullmatch('voc3-[a-z0-9-]+', lab):
    raise SystemExit('Use a disposable voc3- lab')
if subprocess.check_output(['docker','network','inspect',lab,'--format','{{.Internal}}']).strip() != b'true':
    raise SystemExit('Internal network required')
source=pathlib.Path(__file__).resolve().parents[1]
db='synthetic_v3_'+uuid.uuid4().hex
subprocess.run(['docker','exec',lab+'-db','createdb','-U','postgres',db],check=True)
args=['docker','run','--pull=never','--rm','-i','--network',lab,'-w','/app','-v',str(source/'services/api')+':/app:ro']
for env in ['PGHOST=db','PGDATABASE='+db,'PGUSER=postgres','SERVICE_TOKEN=synthetic-test-only','LIVEKIT_API_KEY=evaluation','LIVEKIT_API_SECRET=synthetic-local-example-unit-test-key123','PUBLIC_LIVEKIT_URL=ws://127.0.0.1:1','RECEPTION_LOGIN=evalrecep','SUPERVISOR_LOGIN=evalsuper','RECEPTION_PASSWORD=synthetic-staff-only','SUPERVISOR_PASSWORD=synthetic-super-only','VOCURA_CONTROL=on','VOCURA_CONVERSATION_ENGINE=unified','VOCURA_MODEL=qwen2.5:3b','VOCURA_LISTEN=model','VOCURA_SPEAK=model','VOCURA_WARM=0','VOCURA_THINK_AHEAD=off','VOCURA_SECOND_LOOK=on','HOSPITAL_API_URL=http://hospital.test','HOSPITAL_API_KEY=test-hospital-key','OLLAMA_URL=http://127.0.0.1:9']:
 args+=['-e',env]
if os.environ.get("V3_DIALOGUE_SET") in {"natural", "detours", "public-pair", "blind", "qwen-load","route-compare","route-load"}:
 args+=["-e","V3_DIALOGUE_SET="+os.environ["V3_DIALOGUE_SET"]]
if os.environ.get("V3_DIALOGUE_SET") in ("qwen-load","route-load","route-compare"):
 args+=["-e","MAX_ACTIVE_CALLS=80","-e","MAX_CALLS_PER_MINUTE=100","-e","CALLS_PER_ADDRESS_PER_MINUTE=200"]
if os.environ.get("V3_SUSTAINED")=="1":
 args+=["-e","V3_SUSTAINED=1"]
if os.environ.get("V3_PUBLIC_MOCK")=="1":
 args+=["-e","V3_PUBLIC_MOCK=1"]
p=subprocess.Popen(args+['vocura-api:latest','python','-Bu','-c',probe],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8')
if os.environ.get("V3_DIALOGUE_SET")=="blind":
 import random
 dataset=json.loads(pathlib.Path(os.environ["V3_DATASET"]).read_text(encoding="utf8"))
 random.Random(31917).shuffle(dataset)
 p.stdin.write(json.dumps(dataset)+"\n")
 p.stdin.flush()
calls=0
spans=[]
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for line in p.stdout:
 if line.startswith('LOCAL_MODEL '):
  body=json.loads(line[12:])
  assert body['model']=='qwen2.5:3b'
  body['stream']=False
  body.pop("keep_alive",None)
  calls+=1
  started=time.monotonic()
  try:
   req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
   with opener.open(req,timeout=9) as r: answer=json.load(r)
  except Exception:answer={}
  spans.append(dict(ms=round((time.monotonic()-started)*1000), tokens=answer.get("eval_count"),
                    prompt_tokens=answer.get("prompt_eval_count"), limit=body.get("options",{}).get("num_predict"),
                    failed="message" not in answer))
  p.stdin.write(json.dumps(answer)+'\n');p.stdin.flush()
 elif line.startswith("RESULT "):
  print(json.dumps({"dispatches": calls, "model_calls":spans, **json.loads(line[7:])},ensure_ascii=False),flush=True);calls=0;spans=[]
sys.exit(p.wait())

