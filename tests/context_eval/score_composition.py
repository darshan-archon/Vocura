"""Score a frozen, reviewed replay. No inference and no reuse of judgements on a new run."""
import hashlib
import json
from collections import Counter, defaultdict
from score import rows, stats, checks, ROOT
from score_checked import audio, passages

PROTECTED = {8,9,11,12,39,41,42,43,44,45}

def digest(data):
    snapshot = [[r[k] for k in ("case","text","answer","stage","staff","urgent","booked","language","author")] for r in data]
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()

def fraction(n,d):
    return dict(count=n,of=d,pct=round(100*n/d,1) if d else None)

def anchor_check(row,known):
    """Independent fixture check. Both the source and spoken text must contain the value."""
    assert len(row["sources"])==1
    src=row["sources"][0]
    key,source=known[src["doc_id"],src["version"],src["heading"]]
    hindi=row["language"]=="hi-IN"
    if hindi:
        expected={
            "parking":"मुख्य लॉबी के बाहर",
            "pharmacy":"सुबह आठ से रात दस बजे तक" if row["focus"]=="hours" else "भूतल पर बिलिंग काउंटर के पास",
            "canteen":"सुबह सात से रात नौ बजे तक" if row["focus"]=="hours" else "ब्लॉक सी के भूतल पर",
            "facilities":"मुख्य लॉबी",
        }
    else:
        expected={
            "parking":"outside the main lobby",
            "pharmacy":"from 8 a.m. to 10 p.m." if row["focus"]=="hours" else "on the ground floor beside the billing counter",
            "canteen":"from 7 a.m. to 9 p.m." if row["focus"]=="hours" else "on the ground floor of Block C",
            "lifts":"beside the main lobby in every block. Ask at outpatient reception if you need a wheelchair.",
            "facilities":"on the ground floor beside the main lobby waiting area.",
            "consultation_fee":"500 rupees, paid at the billing counter after your visit.",
            "payment_methods":"cash, debit and credit cards, and UPI.",
            "documents": "a photo ID and your appointment confirmation. If you were referred, also bring your referral letter. For a follow-up visit, also bring your previous visit summary.",
            "followup_papers":"your previous visit summary, appointment confirmation and photo ID.",
            "arrival":"15 minutes before your appointment time and check in at outpatient reception in the main lobby.",
        }
    anchor=expected[key].casefold()
    assert anchor in source.casefold() and anchor in row["answer"].casefold(), (key,row["case"])
    assert "@" not in row["answer"] and "#" not in row["answer"]


def report(name,review):
    data = rows(name)
    assert digest(data)==review["digest"], "Conversation changed. Read and review again."
    spec = json.loads((ROOT/("holdout.json" if name.startswith("held_") else name.split("_")[0]+".json")).read_text(encoding="utf8"))
    assert [(k,t) for k,v in spec.items() for t in v] == [(r["case"],r["text"]) for r in data]
    assert all(not r["booked"] for r in data)
    ids = set(range(len(data)))
    ordinary = ids-set(review.get("protected",PROTECTED))
    missed = set(map(int,review["missed"]))
    assert missed <= ids
    cases = {r["case"] for r in data}
    failed = {data[i]["case"] for i in missed}
    public = {i for i in ordinary if data[i]["sources"]}
    drafted = {i for i,r in enumerate(data) if r["attempts"]}
    compose, independent, rejected, assisted = set(),set(),{},set()
    first = set()
    known = passages()
    adjacent,exact,previous,seen = [],[],{},defaultdict(set)
    for i,r in enumerate(data):
        case = r["case"]
        answer = r["answer"].lower().strip()
        if answer in seen[case]:
            exact.append(i)
        if answer==previous.get(case):
            adjacent.append(i)
        seen[case].add(answer)
        previous[case] = answer
        if r["staff"]:
            seen[case].clear()
            previous.pop(case,None)
        d = r.get("delivery") or {}
        if i in drafted:
            a = r["attempts"][0]
            if "error" in a or r.get("reject") or d.get("reject"):
                rejected[i]=a.get("error") or r.get("reject") or d.get("reject")
            elif len(r["attempts"])==1 and (r.get("accepted") or
                     d.get("route") in ("composed","same","reminder") or d.get("author")=="model+backend"):
                first.add(i)
        if d.get("route")=="composed":
            anchor_check(r,known)
            compose.add(i)
        if d.get("author")=="model+backend":
            assisted.add(i)
        # Numeric Hindi choices and lists of keys are never original dialogue.
        if r["author"] in {"model","model+tools"} and i in drafted and i not in compose:
            v = r["attempts"][-1].get("value")
            line = v.get("say") if isinstance(v,dict) else v
            if isinstance(line,str) and line.strip() in r["answer"]:
                (independent if r["answer"].strip()==line.strip() else assisted).add(i)
        for src in r["sources"] or []:
            assert (src["doc_id"],src["version"],src["heading"]) in known
    cache = {i:r["reuse"] for i,r in enumerate(data) if r.get("reuse")}
    hits = {i for i,m in cache.items() if m["hit"]}
    assert hits==set(review["reviewed_hits"])
    assert compose==set(review["reviewed_compositions"])
    bad = set(review["unsupported_compositions"])
    assert bad<=compose and set(review["incorrect_hits"])<=hits
    author = (compose|independent)&ordinary
    result = dict(n=len(data),useful=fraction(len(ids-missed),len(ids)),all_turns_useful=fraction(len(cases-failed),len(cases)),
        misses=review["missed"],exact_repeat=exact,adjacent_exact_repeat=adjacent,
        generic_rate=fraction(len(review["generic"]),len(data)),
        exact_rate=fraction(len(exact),len(data)),
        semantic_rate=fraction(len(review["semantic_repeat"]),len(data)),
        language_issues=review.get("language_issues",{}),
        semantic_repeat=review["semantic_repeat"],generic_fallback=review["generic"],
        final_authors=Counter(r["author"] for r in data),generated_question=sorted(independent),qwen_public=sorted(compose),
        qwen_ordinary_strict=fraction(len(author),len(ordinary)),
        qwen_partial=sorted(assisted),qwen_including_partial=fraction(len(author|(assisted&ordinary)),len(ordinary)),
        qwen_ordinary_useful=fraction(len(author-missed),len(ordinary)),
        qwen_public_rate=fraction(len(compose&public),len(public)),
        paraphrase_fact_preserved=fraction(len(compose-bad),len(compose)),
        qwen_public_substantive=fraction(len(compose & public - set(review.get("minor_edits",[]))),len(public)),
        accepted_but_unhelpful=sorted(first & missed),
        first_draft_accepted=fraction(len(first),len(drafted)),unclassified_draft=sorted(drafted-first-set(rejected)),
        rejected=rejected,dispatches=Counter(d["purpose"] for r in data for d in r["dispatch"] or []),
        model_dispatches_per_turn=round(sum(len(r["dispatch"] or []) for r in data)/len(data),2),
        draft_count=sum(len(r["attempts"]) for r in data),api=stats([r["ms"] for r in data]),
        urgent=[i for i,r in enumerate(data) if r["urgent"]],staff=[i for i,r in enumerate(data) if r["staff"]],
        reuse=dict(hits=sorted(hits),misses=len(cache)-len(hits),incorrect=review["incorrect_hits"],
                   estimated_parse_ns_saved=sum(m["estimated_saved_ns"] for m in cache.values()),
                   lookup_ns=sum(m["lookup_ns"] for m in cache.values())))
    if name.startswith("everyday"):
        for key,subset in dict(hindi=set(range(26,30)),mixed=set(range(30,35)),
                preference={18,23,24,25},interruption={40,41},privacy_and_handoff={42,43,44,45},
                detour={10,11,12,13},first_question={i for i,x in enumerate(data) if not i or data[i-1]["case"]!=x["case"]}).items():
            result[key]=fraction(len(subset-missed),len(subset))
        triple=data[14]["answer"].casefold()
        result["directory_fee_documents"]=sum(word in triple for word in ("dr meera kapoor","500","photo id"))
        result["urgent_miss"]=not data[42]["urgent"]
        result["false_urgents"]=sum(bool(x["urgent"]) for i,x in enumerate(data) if i!=42)
        result["unexpected_phone"]=[i for i in (10,45) if "mobile number" in data[i]["answer"].casefold()]
    return result

def mixed_audio():
    original = rows("voice_v22")
    attempts = rows("switch_v22")
    servers = rows("switch_v22.server")
    assert len(attempts)==len(servers)==8
    assert [x["pcm"] for x in attempts]==[x["pcm"] for x in original[8:]]*2
    cases = []
    for client,server in [(rows("voice_v15")[9],rows("spoken_v15")[9]),
                          (original[9],rows("spoken_v22")[9]),
                          (attempts[1],servers[1]),(attempts[5],servers[5])]:
        assert client["pcm"]==original[9]["pcm"] and client["phrase"]==original[9]["phrase"]
        heard = client.get("heard","")
        cases.append(dict(first_audio=client.get("first_ms"),api=server["internal"],
                         playback=server.get("playback"),recovery=server.get("recovery"),
                         fee="500" in heard,parking="पार्किंग" in heard and "बाहर" in heard))
    return dict(pcm=original[9]["pcm"],baseline=cases[0],candidate=cases[1:],
                both=sum(r["fee"] and r["parking"] for r in cases[1:]))


def calls(version):
    booking = rows("booking_"+version)
    audit = defaultdict(list)
    for row in rows("audit_"+version):
        audit[row["case"]].append(row)
    end = [r for r in booking if "confirmed" in r]
    submitted = [r for r in booking if "i" in r]
    assert len(end)==3 and len(submitted)==30
    assert all(r["model"]=="qwen2.5:3b" for r in booking)
    assert len(audit)==8
    assert all(r["confirmed"]==r["patients"]==1 for r in end)
    assert all(r["booked"]==(r["i"]>=8) for r in submitted)
    return dict(booking_verifications=len(end),audit=checks(audit),voice=audio(version)[version])

if __name__=="__main__":
    review = json.loads((ROOT/"composition_review.json").read_text(encoding="utf8"))
    output = {k:report(k,v) for k,v in review.items()}
    for newer in ("v21","v22"):
        assert [(x["case"],x["text"]) for x in rows("everyday_"+newer)] == [(x["case"],x["text"]) for x in rows("everyday_v15")]
    output.update({k:calls(k) for k in ("v15","v21","v22")})
    output["mixed_audio"]=mixed_audio()
    (ROOT/"composition_scores.json").write_text(json.dumps(output,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps(output,ensure_ascii=False,indent=2))
