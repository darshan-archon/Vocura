"""First-content token probes with actual request builders. Dedicated runner only."""
import os, time, json
from unittest.mock import patch
import httpx
import model_gate
from compare_ollama import cases

url=os.environ["OLLAMA_URL"]
assert __debug__ and url=="http://host.docker.internal:11446" and os.environ["PGPASSWORD"].startswith("isolated-")
model=model_gate.model()
with httpx.Client(base_url=url,timeout=80) as client:
    client.post("/api/generate",json=dict(model=model,keep_alive=0)).raise_for_status()
    for _ in range(60):
        if not client.get('/api/ps').json()['models']: break
        time.sleep(.5)
    else: raise RuntimeError('Still loaded')
    for rep in range(3):
        for i, (text, expected, invoke) in enumerate(cases()):
            if i not in (0,4,5,7):continue
            def trace(*,body,**kwargs):
                assert body['model']==model
                body.update(stream=True,keep_alive='24h')
                t=time.perf_counter()
                first=None
                content=''
                with client.stream('POST','/api/chat',json=body) as res:
                    res.raise_for_status()
                    for line in res.iter_lines():
                        last=json.loads(line)
                        delta=last['message']['content']
                        if delta and first is None:first=round(1000*(time.perf_counter()-t))
                        content+=delta
                print(json.dumps(dict(model=model,rep=rep,i=i,first=first,ms=round(1000*(time.perf_counter()-t)),
                        count=last['eval_count'],eval=last['eval_duration'],load=last['load_duration'],
                        output=content),ensure_ascii=False),flush=True)
                return httpx.Response(200,request=res.request,json={'message':{'content':content}})
            try:
                with patch.object(model_gate,'chat',trace): invoke()
            except (ValueError,KeyError,TypeError): pass
