"""No replay required. Recompute all measurements from JSONL."""
import collections as co
import math, json, statistics as st
from pathlib import Path

root=Path(__file__).parent
def rows(stem):
    return [json.loads(s) for s in (root/(stem+'.jsonl')).read_text(encoding='utf-8-sig').splitlines() if s.strip()]

def describe(values):
    a=sorted(values)
    if not a:return {"n":0}
    return dict(n=len(a),median=round(st.median(a),2),p95=round(a[math.ceil(.95*len(a))-1],2),max=round(max(a),2))

def resources(a):
    samples=[sum(w[2] for w in r['workers'])/1e9 for r in a]
    cpu=[]
    for x,y in zip(a,a[1:]):
        before={p:t for p,t,_ in x['workers']}
        used=sum(t-before.get(p,t) for p,t,_ in y['workers'])
        cpu.append(used/(y['at']-x['at']))
    return dict(peak_process_tree_RSS_GB=round(max(samples),2),core_equivalents=describe(cpu),
        observed_seconds=round(a[-1]['at']-a[0]['at'],1),core_seconds=round(sum(w[1] for w in a[-1]['workers'])-sum(w[1] for w in a[0]['workers']),1),
        low_available_GB=round(min(r['free'] for r in a)/1e9,2),
        residency=sorted({tuple(m) for r in a for m in r['models']}))

def arm(s):
    main=rows('api'+s)+rows('extra'+s)
    one=[r for r in main if not r['case'].startswith('load-') and r['case']!='hospital']
    distinct=[r for r in rows('unique'+s) if r['case'].startswith('unique-')]
    repeated=[r for r in main if r['case'].startswith('load-')]
    trace=rows('api'+s+'.trace')
    assert all(r['model']==main[0]['model'] and r.get('actual',r['model'])==r['model'] for r in trace)
    streamed=rows('stream'+s)
    out=dict(model=main[0]['model'],hospital_rows=[r['confirmed'] for r in main if r['case']=='hospital'],
         runner=resources(rows('api'+s+'.host')),cold=streamed[0],
         warm_first=describe(r['first'] for r in streamed[1:]),warm_finish=describe(r['ms'] for r in streamed[1:]),
         warm_tps=describe(1e9*r['count']/r['eval'] for r in streamed[1:]),
         ollama_ms=describe(r['total_duration']/1e6 for r in trace if r.get('total_duration')),
         ollama_tps=describe(1e9*r['eval_count']/r['eval_duration'] for r in trace if r.get('eval_duration')),
         ollama_outcomes=co.Counter(str(r.get('code',r.get('error'))) for r in trace))
    def group(a):
        return dict(http=describe(r['ms'] for r in a),dispatched=describe(r['ms'] for r in a if r.get('dispatch')),
            recovery=co.Counter(r['recovery'] for r in a if r.get('recovery')),
            dispatch_results=co.Counter(d['outcome'] for r in a for d in r.get('dispatch',[])),
            source=co.Counter(r.get('author') for r in a),staff=sum(bool(r.get("staff")) for r in a),
            urgent=sum(bool(r.get("urgent")) for r in a),errors=sum('answer' not in r for r in a))
    out.update(single=group(one),distinct=group(distinct),repeated=group(repeated))
    for n in (1,2,3,5):
        out[str(n)]=group([r for r in distinct if r['case'].startswith(f'unique-{n}-')])
    voice=rows('voice'+s)
    spoken=rows('spoken'+s)
    phases=rows('voice'+s+'.trace')
    out['audio']=[]
    for i,r in enumerate(voice):
        if not r.get('first'):continue
        limit=voice[i+1]['start'] if i+1<len(voice) else math.inf
        turns=[z for z in spoken if r['end']<z['at']<limit]
        stt=[z for z in phases if z['event']=='stt' and r['start']<z['start']<limit]
        first=r['end']+r['first']/1000
        synth=[z for z in phases if z['event']=='tts_pcm' and r['end']<z['at']<=first+.01]
        info=dict(trial=r['trial'],i=r['i'],first=r['first'],matches=len(turns),recognitions=len(stt),hold="one moment" in r['heard'].lower())
        if len(turns)==1:
            z=turns[0]
            info.update(api=z['internal'],dispatch=z['dispatch'],source=z['author'],recovery=z.get('recovery'))
        if len(stt)==1:
            info.update(endpoint_to_stt=round((stt[0]['start']-r['end'])*1000),stt=round((stt[0]['at']-stt[0]['start'])*1000))
        if synth:info.update(tts_first_pcm=round((synth[0]['at']-synth[0]['start'])*1000),pcm_to_receiver=round((first-synth[0]['at'])*1000))
        out['audio'].append(info)
    return out

if __name__=='__main__':
    out={s:arm(s) for s in '34'}
    def key(s):
        return {(r['case'],r['i']):r for k in ('api','extra','unique') for r in rows(k+s) if 'i' in r}
    a,b=map(key,'34')
    assert all(a[k]['text']==b[k]['text'] for k in a.keys()&b.keys())
    out['unpaired']=sorted(a.keys()^b.keys())
    out['matched_inputs']=len(a.keys()&b.keys())
    out['same_answers']=sum(a[k].get('answer')==b[k].get('answer') for k in a.keys()&b.keys())
    prompts=[co.Counter(r['prompt'] for r in rows('api'+s+'.trace')) for s in '34']
    out['identical_request_bodies_excluding_tag']=sum((prompts[0]&prompts[1]).values())
    (root/'summary.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
