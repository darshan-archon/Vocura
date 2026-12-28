"""Three synthetic call scenarios. Only invented prompts, no real identity or audio."""
import json
import os
from uuid import uuid4
import time
import httpx

CASES=[
 ("english","en-IN",["Could you remind me where the cafeteria is?",
                     "And how late does it stay open?",
                     "Sorry, I meant the pharmacy."]),
 ("hindi","hi-IN",["मुझे बताइए कैंटीन कहाँ है?",
                  "अच्छा वह कब खुलती है?",
                  "फिर से बताइए"]),
 ("hinglish","hi-IN",["Achha pharmacy kidhar hai?",
                      "Aur woh kab band hoti hai?",
                      "Actually canteen kahan hai?"]),
]


def fixture(req):
    body=json.loads(req.content)
    msg=body["messages"][0]["content"]
    question=body["messages"][1]["content"]
    if body["response_format"]["json_schema"]["name"]=="help":
        phrases=json.loads(question.split("Phrases: ")[1])
        move="type" if "type" in phrases else "purpose" if "purpose" in phrases else next(iter(phrases))
        sep=(" से " if "Hindi" in msg or "Hindi" in question else " helps me ") if move=="purpose" else " "
        if move=="alternative" and "English" in msg:
            content=dict(answer="We can discuss "+" ".join(phrases[move]))
        else:
            content=dict(answer=sep.join(phrases[move]))
        return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
            message=dict(role="assistant",content=json.dumps(content)))],
            usage=dict(total_tokens=220,completion_tokens=40)))
    if "Second pair:" in question:
        import re
        spans=re.findall("«([^»]+)»",question)
        def sentence(subject,fact):
            if "English" in msg:
                return f"{subject} is open {fact}." if "a.m." in fact else f"{subject} is {fact}."
            if "सुबह" in fact:
                return f"{subject} {fact} खुली रहती है।"
            if "500 रुपये" in fact:
                return f"{subject} {fact}।"
            if "यूपीआई" in fact:
                return f"{subject} पर {fact} से भुगतान कर सकते हैं।"
            return f"{subject} {fact} है।"
        content=dict(answer=sentence(*spans[:2]),followup=sentence(*spans[2:]))
        return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
            message=dict(role="assistant",content=json.dumps(content)))],
            usage=dict(total_tokens=215,completion_tokens=52)))
    a,b=question.split("Required phrases: ")[1].split(" and «",1)
    subject=a.strip("«»")
    fact=b.removesuffix("».")
    text=f"You'll find {subject} {fact}." if "English" in msg else f"{subject} {fact} है।"
    if ".hours." in body["messages"][1]["content"]:
        text=f"{subject} is open {fact}." if "English" in msg else f"{subject} {fact} खुली रहती है।"
    return httpx.Response(200,json=dict(model=body["model"],choices=[dict(finish_reason="stop",
        message=dict(role="assistant",content=json.dumps(dict(answer=text))))],
        usage=dict(total_tokens=175,completion_tokens=35)))


def exercise(client,db,hospital,provider,mode):
    headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]}
    # The trial runs in its own process, one turn at a time. Keep only
    # validator rule names, never discarded model text.
    import public_dialogue
    errors=[]
    timings=[]
    report=provider.report
    def measured(outcome):
        timings.append(round(outcome.network_ms))
        return report(outcome)
    provider.report=measured
    original=public_dialogue.render
    def observed(*args):
        try:
            return original(*args)
        except ValueError as exc:
            label=str(exc)
            if label in {"wrong agreement","wrong relation","missing time relation","missing relation",
                         "missing approved span","unreviewed claim","unexpected punctuation",
                         "incoherent phrase","wrong language","ambiguous sentence",
                         "unsupported payment relation","fee already contains a complete predicate",
                         "bad sentence","missing facts","unexpected label","missing second answer",
                         "bad follow-up","bad brief"}:
                errors.append(label)
            raise
    import workflow_dialogue
    check=workflow_dialogue.Inquiry.validate
    def why(self,obj,lang):
        try:
            return check(self,obj,lang)
        except ValueError as exc:
            errors.append(str(exc))
            raise
    workflow_dialogue.Inquiry.validate=why
    public_dialogue.render=observed
    for group,lang,requests in CASES:
        if os.getenv("V3_REPLAY_DIALOGUE")=="1":
            with open("/replay.json",encoding="utf8") as replay:
                requests=json.load(replay)[group]
        target=os.getenv("V3_PROVIDER_CASE")
        if (target=="phone_recheck" and group!="hinglish") or (target=="fee_recheck" and group!="hindi"):
            continue
        if not requests:
            continue
        if os.getenv("V3_EXTENDED")=="1":
            requests=[""]*5
        opened=client.post("/api/calls",json=dict(language=lang,device=str(uuid4()))).raise_for_status().json()
        call=opened["call"]
        epoch=client.post(f"/internal/calls/{call}/owner",headers=headers).raise_for_status().json()["epoch"]
        previous=None
        for pos,text in enumerate(requests):
            if os.getenv("V3_FRESH_PUBLIC")=="1":
                print("CALLER "+group+" "+str(pos),flush=True)
                text=json.loads(input())
            recorded={}
            if os.getenv("V3_AUDIO_EXCHANGE")=="1":
                print("VOICE "+json.dumps(dict(text=text,lang=lang,out=False)),flush=True)
                incoming=json.loads(input())
                recorded.update(synthetic=text,incoming=incoming)
                text=incoming["transcript"]
                if not text.strip():
                    raise RuntimeError("Blank synthetic ASR")
            timings.clear()
            errors.clear()
            uid=str(uuid4())
            data=dict(call_id=call,turn_id=uid,owner_epoch=epoch,text=text,bilingual=True)
            if previous:
                data["heard"]=dict(turn_id=previous,phase="completed",after_playout=True)
            start=time.monotonic()
            # The prelude tests the same approved explanation with Groq offline.
            # Only the final question uses a live provider reservation.
            from contextlib import nullcontext
            from unittest.mock import patch
            import restricted_groq
            prelude=target=="phone_recheck" and pos==1 and mode=="live"
            with (patch.object(provider,"ask",return_value=restricted_groq.Outcome("timeout"))
                  if prelude else nullcontext()):
                ans=client.post("/internal/turn",headers=headers,json=data).raise_for_status().json()
            elapsed=round((time.monotonic()-start)*1000)
            meta=db.execute("SELECT dialogue FROM turns WHERE turn_id=%s",(uid,)).fetchone()[0]
            if hospital.writes or db.execute("SELECT count(*) FROM bookings").fetchone()[0]:
                raise RuntimeError("Unexpected write")
            usage=provider.budget.status()
            trace=meta.get("provider_trace") or {}
            row=dict(mode="simulated_prelude" if prelude else mode,groq_ms=timings[:],help=meta.get("support_move"),rejection=errors[:1],group=group,question=text,reply=ans["reply"],ms=elapsed,
                     language=ans.get("language"),urgent=ans.get("triage"),trace=trace,
                     decision=meta.get("decision"),composition=meta.get("composition"),
                     brief=meta.get("public_brief"),move=meta.get("public_move"),
                     attempts=usage["requests"],estimated_nano_usd=usage["estimated_nano_usd"])
            if trace.get("http")==429:
                row["provider_cooldown_s"]=max(0,round(provider.until-provider.clock()))
            if recorded:
                if not ans["reply"]:
                    raise RuntimeError("Silent response")
                print("VOICE "+json.dumps(dict(text=ans["reply"],lang=ans.get("language") or lang,out=True)),flush=True)
                outgoing=json.loads(input())
                row.update(**recorded,outgoing=outgoing,
                           speech_to_reply_ms=incoming["asr_ms"]+elapsed+outgoing["remote_ms"])
            print("SAMPLE "+json.dumps(row,default=int),flush=True)
            previous=uid if ans["reply"] else None
            if mode=="live" and trace.get("http") in (401,403,429):
                raise SystemExit("Live trial halted")
        client.post(f"/api/calls/{call}/end",json={"secret":opened["close_secret"]}).raise_for_status()
        if not db.execute("SELECT closed_at IS NOT NULL FROM calls WHERE id=%s",(call,)).fetchone()[0]:
            raise RuntimeError("Unclosed call")
    provider.report=report
    public_dialogue.render=original
    workflow_dialogue.Inquiry.validate=check
