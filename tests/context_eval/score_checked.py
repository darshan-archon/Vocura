"""Offline scoring. Check the actual guide text, document ID and version, not just a routing label."""
from collections import Counter
import json
from score_adaptive import base, load, score, summary, timing


def passages():
    result = {}
    for filename in (base.parents[1]/"services/api/knowledge").glob("hospital-guide-*.json"):
        for doc in json.loads(filename.read_text(encoding="utf8"))["documents"]:
            if doc["status"] != "approved_demo":
                continue
            for s in doc["sections"]:
                source = doc["document_id"], doc["version"], s["heading"]
                result[source] = s["fact_key"], s["passage"]
    return result


def check_source(row, expected, guide):
    if row["stage"] or row["staff"] or row["urgent"] or row["booked"]:
        return False
    for source in row.get("sources") or []:
        source_key = source["doc_id"], source["version"], source["heading"]
        key, text = guide.get(source_key,(None,None))
        if key == expected and text in row["answer"]:
            return True
    return False


def public():
    specs = json.loads((base/"phrasing.json").read_text(encoding="utf-8-sig"))
    expected = [(f"{key}-{i}",text) for key,phrases in specs.items() for i,text in enumerate(phrases)]
    assert all(len(phrases)>=10 for phrases in specs.values())
    guide = passages()
    results = {}
    for arm in ("before","v12"):
        rows = load("phrasing_"+arm)
        assert [(r["case"],r["text"]) for r in rows]==expected
        by_subject = Counter({key:0 for key in specs})
        missed = []
        topic = 0
        for r in rows:
            key = r["case"].rsplit("-",1)[0]
            topic += int(key in (r.get("topics") or []))
            if check_source(r,key,guide):
                by_subject[key] += 1
            else:
                missed.append(r["case"])
        results[arm] = dict(**summary(rows),topic=topic,
            expected_passage=sum(by_subject.values()),matched_by_subject=by_subject,
            unmatched=missed,phone_stage=sum(r["stage"]=="phone" for r in rows))
    return results


def audio(after="v15"):
    output = {}
    old = load("v5-quiet3")
    for arm,client,server,events in (
        ("v5",old,load("v5-spoken3"),load("v5-audio3.trace")),
        (after,load("voice_"+after),load("spoken_"+after),load("voice_"+after+".trace"))):
        assert [(t["mode"],t["i"],t["pcm"]) for t in old] == [(t["mode"],t["i"],t["pcm"]) for t in client]
        first = [t["first_ms"] for t in client if t.get("first_ms",-1)>=0 and not t.get("hold")]
        output[arm] = dict(n=len(client),server=len(server),finished=sum(t.get("playback")=="completed" for t in server),
            errors=sum("error" in t for t in client),holds=sum(t.get("hold",False) for t in client),
            usable=len(first),first_ms=timing(first),api_ms=timing([t["internal"] for t in server]),
            event_ms={event:timing([round((t["at"]-t["start"])*1000) for t in events if t["event"]==event])
                      for event in ("stt","tts_pcm")})
    return output


def returning():
    rows = load("returning_v15")
    cases = json.loads((base/"returning.json").read_text(encoding="utf8"))
    assert [(x["case"],x["text"]) for x in rows] == [(c,t) for c,ts in cases.items() for t in ts]
    guide = passages()
    outcomes = Counter()
    for r in rows:
        code = r["case"]
        assert not r["booked"] and not r["stage"]
        if code == "registered-alert":
            assert r["staff"] and r["urgent"]
            outcomes["urgent_request"] += 1
        elif code == "registered-private":
            assert r["topics"] == ["privacy"] and not r["urgent"]
            outcomes["privacy"] += 1
        else:
            key = "registration" if code.startswith("new-") or (
                code == "registered-contrast" and r["text"] == cases[code][0]) else "registration_policy"
            assert check_source(r,key,guide), code
            outcomes[key] += 1
    return dict(**summary(rows), outcomes=outcomes)


def bookings():
    rows = load("booking_v15")
    outcome = {}
    for case in ("new","book-hi","book-mix"):
        turns = [r for r in rows if r["case"]==case]
        assert [t["i"] for t in turns] == list(range(10))
        assert all(not t["staff"] and not t["urgent"] for t in turns)
        assert [t["i"] for t in turns if t["booked"]] == [8,9]
        [result] = [r for r in rows if r["case"]==case+"-hospital"]
        assert result["confirmed"] == result["patients"] == 1
        outcome[case] = dict(confirm_index=8,booked=result["confirmed"],patients=result["patients"])
    return outcome


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled")
    result = score("v15","v15_review.json")
    result["prior_replay"] = score("v12","v12_review.json")
    from score import checks
    audit = load("audit_v15")
    result["audit"] = checks({x["case"]:[r for r in audit if r["case"]==x["case"]] for x in audit})
    result.update(public=public(), voice=audio(), voice_previous_runs={k: audio(k)[k] for k in ("v13","v14")},
                  returning=returning(), bookings=bookings())
    print(json.dumps(result,indent=2))
