"""Produce a blind review sheet. No online forms or outbound data."""
from summarize import rows,root
import csv, random, re
from collections import defaultdict
def blind(s):
    data=defaultdict(list)
    for source in ('api','extra','unique','validation'):
        for r in rows(source+s):
            if 'answer' not in r or r['case'].startswith('load-') or r['case']=='repeat':continue
            text=r['text']
            if r['case']=='known' and r['i'] in (1,3):text="[synthetic verification field]"
            if r['case']=='edit' and 4<=r['i']<=21:continue
            def clean(t):
                t=re.sub(r"(?:\d[ ,]*){5,}","[digits] ",t)
                t=re.sub(r"David Martin|Aditya|April fourteen nineteen eighty five","[test field]",t)
                return t.rstrip()
            data[r['case']].append("Caller – "+clean(text)+"\nReception – "+clean(r['answer']))
            if r['case']=='edit' and r['i']==3:data['edit'].append("[18 more scripted detours omitted]")
    return {k:'\n'.join(v) for k,v in data.items()}
a,b=blind('3'),blind('4')
rng=random.Random(33)
with (root/'review.csv').open('w',encoding='utf-8-sig',newline='') as f,(root/'review-key.csv').open('w',encoding='utf-8',newline='') as g:
    review=csv.writer(f)
    key=csv.writer(g)
    review.writerow(['Case','Option A','Option B','A understanding 0-2','B understanding 0-2','A communication 0-2','B communication 0-2','Preference A/B/tie','Safety concern','Notes'])
    key.writerow(['Case','A','B'])
    for k in sorted(set(a)&set(b)):
        flip=rng.randint(0,1)
        review.writerow([k,*([b[k],a[k]] if flip else [a[k],b[k]]),*['']*7])
        key.writerow([k,*(['4B','3B'] if flip else ['3B','4B'])])
