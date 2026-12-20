"""Stop only the sandbox Ollama listener created by start.ps1."""
from pathlib import Path
from urllib.request import urlopen,Request
import psutil,json,time
path=Path(__file__).parent/'runner.pid'
p=psutil.Process(int(path.read_text().strip()))
if (p.name().lower()!='ollama.exe' or p.cmdline()[1:]!=['serve'] or
        p.environ().get('OLLAMA_HOST')!='127.0.0.1:11446'):
    raise RuntimeError("Unexpected process, refusing to stop")
url="http://127.0.0.1:11446/api/"
for m in json.load(urlopen(url+'ps',timeout=4))['models']:
    if m['model'] not in ('qwen2.5:3b','qwen3.5:4b'):raise RuntimeError('Unexpected runner')
    data=json.dumps(dict(model=m['model'],keep_alive=0)).encode()
    urlopen(Request(url+'generate',data=data,headers={'Content-Type':'application/json'}),timeout=15).close()
for _ in range(20):
    if not json.load(urlopen(url+'ps',timeout=4))['models']:break
    time.sleep(.5)
else:raise RuntimeError('Still loaded')
p.terminate()
p.wait(timeout=10)
path.unlink()
