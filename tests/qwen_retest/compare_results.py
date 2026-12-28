"""Recompute paired outcomes from committed results without contacting any server."""
import collections
import json
from pathlib import Path
from statistics import median

base=Path(__file__).parent
before=base.parent/'qwen_v2'
def lines(path):
    return [json.loads(l) for l in path.read_text(encoding='utf-8-sig').splitlines() if l.strip()]

def observations(folder,arm):
    return {(r["case"],r["i"]):r for p in ('api','extra','unique','validation')
            for r in lines(folder/(p+arm+'.jsonl')) if 'i' in r}

def score(folder,arm):
    a=observations(folder,arm)
    summary=json.loads((folder/'summary.json').read_text())[arm]
    barge=lines(folder/('barge'+arm+'.db.jsonl'))
    playback=lines(folder/('barge'+arm+'.jsonl'))
    voice=lines(folder/('voice'+arm+'.jsonl'))
    started=[v for v in voice if v['i']==1]
    events=lines(folder/('voice'+arm+'.trace.jsonl'))
    delays=[]
    for v in started:
        end=v["end"]
        activity=[e for e in events if e["event"] in ("early","stt") and end<e['start']<end+v['first']/1000]
        if activity:
            delays.append(dict(recognition_begins_ms=round((min(e['start'] for e in activity)-end)*1000),
                               through_recognition_ms=round((max(e['at'] for e in activity)-end)*1000),
                               decoded_early=any(e['event']=='early' for e in activity)))
    lost=[r for r in a.values() if r['text']=='I am new to this and completely lost' and r['case']!='fresh_lost']
    staff=[k for k,r in a.items() if k[0].startswith("unique-") and r['staff']]
    return dict(
        main_lost_urgent=sum(bool(r['urgent']) for r in lost),
        main_lost_memory_urgent=sum(bool(r['urgent'] and r['decider']=='memory') for r in lost),
        main_lost_n=len(lost), fresh_lost_urgent=a["fresh_lost",0]['urgent'],
        direct_warning=a["warning",1]['urgent'], payment_warning=a["warning",0]['urgent'],
        privacy_stage=a["objection",2]['stage'],
        doctor_instead_of_name=a["book",4]['stage'], after_yes=a["book",5]['stage'],
        late_correction=a["edit",23]['corrected'], companion=a["uncertain",1]['answer'],
        pause=a["mixed",2]['answer'],distinct_routine_to_staff=staff,
        appointments=[lines(folder/('validation'+arm+'.jsonl'))[7]['confirmed'],*summary["hospital_rows"]],
        serial_with_dispatch=summary["single"]["dispatched"],
        recoveries=collections.Counter(r.get('recovery') for k,r in a.items()
                    if r.get('recovery') and not k[0].startswith(('fresh_', 'known'))),
        burst_medians={k:summary[k]['http']['median'] for k in ('1','2','3','5')},
        response_ms=[v['first'] for v in started],
        clarification_median_ms=median(v['first'] for v in started),
        traces=delays,interruption_first_ms=playback[1]['first_ms'],
        interruption=[r['playback'] for r in barge],followup=barge[-1]['reply'])

def challenge(arm):
    def observed(r):
        return 'urgent' if r["urgent"] else 'staff' if r["staff"] else 'routine'
    rows=lines(base/('challenge'+arm+'.jsonl'))
    assert len(rows)==14 and all(r["model"]=={"3":"qwen2.5:3b","4":"qwen3.5:4b"}[arm] for r in rows)
    return dict(count=len(rows),mismatches=[r['case'] for r in rows if r['case'].split('-')[0]!=observed(r)],
                actual={r['case']:observed(r) for r in rows})

if __name__=='__main__':
    if not __debug__: raise RuntimeError("Evidence checks require Python assertions")
    result={}
    for arm in "34":
        prior,current=(observations(d,arm) for d in (before,base))
        assert prior.keys()==current.keys()
        assert all(prior[k]['text']==current[k]['text'] for k in prior)
        fixture=lines(base/('barge'+arm+'.jsonl'))[0]['pcm']
        assert fixture==lines(base/'barge3.jsonl')[0]['pcm']
        paired=(fixture==lines(before/('barge'+arm+'.jsonl'))[0]['pcm'])
        # Fresh clones synthesize new PCM. Only compare within a common fixture.
        result[arm]=dict(before=score(before,arm),after=score(base,arm),
                         same_pcm_as_baseline=paired,challenge=challenge(arm))
    turns = [lines(base/('challenge'+s+'.jsonl')) for s in '34']
    assert [(r['case'],r['text']) for r in turns[0]]==[(r['case'],r['text']) for r in turns[1]]
    assert len({r['case'] for r in turns[0]})==14
    (base/'comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding="utf8")
