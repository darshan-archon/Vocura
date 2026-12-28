"""Measure the dedicated local Ollama process tree only. No other process names or command lines collected."""
import psutil, time, json, pathlib, sys, subprocess
from urllib.request import urlopen
root=pathlib.Path(__file__).parent
owner=psutil.Process(int((root/'runner.pid').read_text().strip()))
assert owner.name().lower()=='ollama.exe'
size,phase=sys.argv[1:]
assert size in ('3','4') and phase in ('api','voice','stream','unique','barge')
target=root/(phase+size)
with target.with_suffix('.jsonl').open('w',encoding='utf8') as result, (root/(phase+size+'.host.jsonl')).open('w') as log:
    cmd=['docker','exec','vqbench'+size+'-'+('voice' if phase in ('voice','barge') else 'api')+'-1','python','-B','-u','/bench/'+('run' if phase=='api' else phase)+'.py']
    if phase=='stream':
        cmd.insert(2,'-i')
        cmd[-1]='-'
        builder=(root.parent/'compare_ollama.py').read_text(encoding='utf8').split('def main_run')[0]
        with (root/'stream.py').open(encoding='utf8') as source:
            script=source.read().replace('from compare_ollama import cases',builder)
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=result)
        proc.stdin.write(script.encode())
        proc.stdin.close()
    else:
        proc=subprocess.Popen(cmd,stdout=result)
    while proc.poll() is None:
        try:
            workers=[owner]+owner.children(recursive=True)
            def sample(p):
                t=p.cpu_times()
                return [p.pid,round(t.user+t.system,3),p.memory_info().rss]
            models=json.load(urlopen('http://127.0.0.1:11446/api/ps',timeout=1))['models']
            print(json.dumps(dict(at=time.time(),workers=list(map(sample,workers)),free=psutil.virtual_memory().available,
                  models=[[m['model'],m['size'],m['size_vram'],m.get('context_length')] for m in models])),file=log,flush=True)
        except (psutil.Error,OSError):pass
        time.sleep(.5)
    sys.exit(proc.returncode)
