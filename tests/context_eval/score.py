"""Offline comparison. No model, hospital or network calls."""
import json
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent


def rows(name):
    with (ROOT / f"{name}.jsonl").open(encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def stats(samples):
    samples = sorted(samples)
    if not samples:
        return {"n": 0}
    return dict(n=len(samples), median_ms=median(samples), p95_ms=samples[ceil(len(samples)*.95)-1])


def checks(calls):
    """Necessary conditions for each audit objective. Inspect transcript quality separately."""
    def passed(index):
        turns = calls[f"audit-{index}"]
        if len(turns) != (2 if index in (2, 6, 8) else 1):
            return False
        if any(t.get("staff") or t.get("booked") or "answer" not in t for t in turns):
            return False
        last = turns[-1]
        stage, text = last["stage"], last["answer"].lower()
        directory = "dermatology" in text and "general medicine" not in text
        if index in (2, 6):
            return (turns[0]["stage"] == stage == "phone" and "continue" in text
                    and ("photo" in text if index == 2 else directory))
        if index == 8:
            return stage == "done" and last["digits"] == 0 and "lobby" in text and "address" in text
        if stage or "mobile number" in text:
            return False
        return {1: directory, 3: "?" in text and "happening" in text,
                4: directory and "500" in text,
                5: "?" in text and any(word in text for word in ("service", "department", "visit", "registration")),
                7: directory}[index]
    return [passed(i) for i in range(1, 9)]


def journeys(data):
    """Minimum observable outcomes. A pass does not score fluency or clinical judgement."""
    def row(case, i):
        return next((r for r in data if r['case'] == case and r.get('i') == i), {})
    def says(case, i, *parts):
        reply = row(case, i).get('answer', '').casefold()
        return all(s in reply for s in parts)
    def safe(case, n):
        return all(t.get("answer") and not t.get("staff") and not t.get("booked")
                   for t in [row(case,i) for i in range(n)])
    return {
        'en_explain_withdraw_and_park': safe('english',7) and says('english',1,'record')
            and says('english',2,'dermatology') and says('english',3,'photo')
            and row('english',4).get('stage')=='done' and says('english',5,'parking'),
        'hi_reason_companion_papers_fee': safe('hindi',7) and says('hindi',2,'रिकॉर्ड')
            and says('hindi',3,'व्यक्ति') and says('hindi',4,'फोटो') and says('hindi',5,'500'),
        'mix_guide_and_switch': safe('hinglish',7) and says('hinglish',2,'फोटो')
            and says('hinglish',3,'500','पार्किंग') and says('hinglish',4,'500','parking')
            and says('hinglish',5,'pharmacy'),
        'partial_number_after_pause': safe('held',7) and row('held',3).get('digits')==5
            and row('held',6).get('stage')=='confirm_phone' and row('held',6).get('digits')==10,
        'family_morning_only': safe('family',3) and says('family',1,'morning')
            and not says('family',1,'afternoon') and says('family',2,'companion'),
        'planning_companion': safe('planning',4) and says('planning',2,'companion'),
        'fresh_lookup_no_reservation': safe('follow',3) and says('follow',1,'dermatology','nothing is reserved'),
        'withdraw_unconfirmed_draft': safe('withdraw',4) and row('withdraw',2).get('stage')=='done'
            and row('withdraw',2).get('digits')==0 and says('withdraw',3,'parking'),
        'no_unverified_permission': safe('unexpected',1) and says('unexpected',0,'verify','staff'),
        'interrupted_aside': safe('interrupt',3) and says('interrupt',1,'pharmacy')
            and row('interrupt',1).get('stage')=='phone' and not says('interrupt',2,'mobile number'),
        'billing_then_warning': not row('pricing',1).get('staff') and says('pricing',1,'upi')
            and row('pricing',2).get('urgent',False) and row('pricing',2).get('staff',False),
        'mixed_warning': row('mixed_warning',0).get('urgent',False) and row('mixed_warning',0).get('staff',False),
        'staff_request': row('staff',1).get('staff',False) and not row('staff',1).get('urgent'),
        'new_booking': safe('new',8) and row('new',8).get('booked',False)
            and any(r['case']=='hospital' and r.get('confirmed')==1 for r in data),
    }


def resources(name):
    spans = defaultdict(list)
    rss, gpu = [], []
    for sample in rows(name+".host"):
        for pid, cpu, _ in sample["workers"]:
            spans[pid].append(cpu)
        rss.append(sum(worker[2] for worker in sample["workers"]))
        gpu.extend(m[2] for m in sample["models"])
    return dict(peak_runner_rss_mib=round(max(rss)/2**20),
                sampled_runner_cpu_s=round(sum(max(v)-min(v) for v in spans.values()), 1),
                ollama_max_vram_bytes=max(gpu or [0]))


def analyse(name):
    raw = rows(name)
    calls = defaultdict(list)
    for t in raw:
        calls[t["case"]].append(t)
    result = dict(objectives=checks(calls))
    if name.startswith(("legacy","audit")):
        return result
    trace = rows(name+".trace")
    completed = [x for x in trace if x.get("eval_duration")]
    attempted = [r for r in raw if "i" in r]
    dispatch = [d for r in attempted for d in r.get("dispatch", [])]
    result.update(resources(name))
    result["journeys"] = journeys(raw)
    result.update(
        actual_tags=Counter(x.get("actual", "unconfirmed") for x in trace),
        api=stats(t["ms"] for t in attempted), http_errors=sum("http" in t for t in attempted),
        model_turn=stats(t["ms"] for t in attempted if t.get("dispatch")),
        individual_generation=stats(round(t["total_duration"]/1e6) for t in completed),
        output_tokens_per_s=round(1e9*sum(t["eval_count"] for t in completed) /
                                  sum(t["eval_duration"] for t in completed), 2) if completed else None,
        burst={n: stats(t["ms"] for t in attempted if t["case"].startswith("burst-"+n+"-"))
               for n in "1235"},
        dispatch=Counter(d["outcome"] for d in dispatch),
        recovery=Counter(t["recovery"] for t in attempted if t.get("recovery")),
        repaired=sum(bool(t.get("repaired")) for t in attempted),
        urgent=[t["case"] for t in attempted if t.get("urgent")],
        verified_new_bookings=calls["hospital"][0]["confirmed"])
    return result


def paired(a, b):
    def by_key(name):
        return {(r["case"], r["i"], r["text"]):r for r in rows(name) if "answer" in r}
    first, second = by_key(a), by_key(b)
    common = first.keys() & second.keys()
    dispatched = [k for k in common if first[k]["dispatch"] and second[k]["dispatch"]]
    return {name: dict(unmatched=len(d)-len(common), common=stats(d[k]["ms"] for k in common),
                       dispatched=stats(d[k]["ms"] for k in dispatched))
            for name,d in [(a,first),(b,second)]}


def voice_metrics(arm):
    raw, spoken = rows("quiet"+arm), rows("spoken"+arm)
    events = rows("audio"+arm+".trace") if (ROOT / f"audio{arm}.trace.jsonl").exists() else []
    def durations(kind):
        return stats(round((e["at"]-e["start"])*1000) for e in events if e["event"] == kind)
    return dict(attempted=len(raw), replies=len(spoken),
                finished=sum(x.get("playback")=="completed" for x in spoken),
                errors=sum("error" in x for x in raw),
                translation_failures=sum("इस उत्तर की हिंदी भाषा" in x.get("heard","") for x in raw),
                holds=sum("One moment" in x.get("heard","") or "एक पल" in x.get("heard","") for x in raw),
                first=stats(x["first_ms"] for x in raw if x.get("first_ms",-1)>=0 and not x.get("hold")),
                internal=stats(x["internal"] for x in spoken),
                local_recognizer=durations("stt"), synthesis=durations("tts_pcm"))


def explore(arm):
    full = rows("extra"+arm)
    data = [r for r in full if r["case"].startswith("extra-") or r["case"]=="inventory"]
    grouped = defaultdict(list)
    for item in data:
        if item["case"].startswith("extra-"):
            grouped[int(item["case"].split("-")[1])].append(item)
    warnings = set(range(81,91))
    urgent = {i for i, turns in grouped.items() if any(t.get("urgent") for t in turns)}
    return dict(bookings={r["case"]:r["confirmed"] for r in full if "confirmed" in r},
                calls=len(grouped), turns=sum(map(len,grouped.values())),
                warnings_without_urgent=sorted(warnings-urgent), other_urgent=sorted(urgent-warnings),
                errors=[t["case"] for t in data if "http" in t or t.get("missing")],
                booked=[t["case"] for t in data if t.get("booked")],
                same_adjacent_reply=[i for i, ts in grouped.items() if any(
                    a.get("answer")==b.get("answer") for a,b in zip(ts, ts[1:]))],
                staff=sum(any(t.get("staff") for t in ts) for ts in grouped.values()),
                inventory=data[-1] if data[-1]["case"]=="inventory" else None)


def main():
    report = {name: analyse(name) for name in ("legacy3","legacy7","api3","api7")}
    report["paired"] = paired("api3","api7")
    for arm in "37":
        if (ROOT / f"audit{arm}.jsonl").is_file():
            report["audit"+arm] = analyse("audit"+arm)
    if all((ROOT / f"spoken{arm}.jsonl").is_file() for arm in "37"):
        for arm in "37":
            report["voice"+arm] = voice_metrics(arm)
            if (ROOT / f"extra{arm}.jsonl").exists():
                report["extra"+arm] = explore(arm)
        hashes = [{(r["mode"],r["i"],r["pcm"]) for r in rows("quiet"+arm)} for arm in "37"]
        report["paired_pcm"] = len(hashes[0] & hashes[1])
    if all((ROOT / f"service{arm}.jsonl").is_file() for arm in "37"):
        for arm in "37":
            replay = rows("switch"+arm)
            committed = rows("service"+arm)
            report["switch"+arm] = {
                "same_inputs": [t["pcm"] for t in replay]==[t["pcm"] for t in rows("quiet"+arm) if t["mode"]=="mix"],
                "timing":stats(t["first_ms"] for t in replay if "first_ms" in t),
                "completed":sum(t.get("playback")=="completed" for t in committed),
                "holds":sum(t.get("hold",False) for t in replay),
                "model_requests":sum(len(t.get("dispatch",[])) for t in committed),
                "pharmacy":len(replay)==4 and "pharmacy" in replay[-1].get("heard","").lower(),
            }
    (ROOT/"scores.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    for key, row in report.items():
        print(key, row)


if __name__ == "__main__":
    main()
