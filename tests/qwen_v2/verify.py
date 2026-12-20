"""Structural evidence checks. Passing these does not certify conversation quality."""
from summarize import root, rows
from collections import Counter
import json,hashlib
assert __debug__
metadata=json.loads((root/"runtime.json").read_text(encoding="utf8"))
assert all(hashlib.sha256((root.parents[1]/p).read_bytes()).hexdigest()==h for p,h in metadata['source'].items())
for path in root.glob("*.jsonl"):
    assert rows(path.stem),path.name
for n in ("api","extra","unique","validation"):
    def items(s):
        return Counter((r["case"],r["i"],r["text"]) for r in rows(n+s) if "i" in r)
    assert items("3")==items("4") and max(items("3").values())==1,n
assert rows("barge3")[0]["pcm"]==rows("barge4")[0]["pcm"]
for s,m in (("3","qwen2.5:3b"),("4","qwen3.5:4b")):
    for n,count in [('api',89),('extra',24),('unique',14),('validation',13),('stream',12)]:
        data=rows(n+s)
        assert len(data)==count and all(r['model']==m for r in data),(n,s,len(data))
    assert len(rows('voice'+s))==6 and len(rows('spoken'+s))==6
    pairs=rows("validation"+s)
    print(s,"existing doctor appointment count",pairs[7].get("confirmed"))
    print(s,"playback observations",[r.get("playback") for r in rows('barge'+s+'.db')])
print('Evidence integrity checks passed.')
