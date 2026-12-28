"""Read-only capture. Deliberately exclude environment files, credentials, records and network addresses other than Ollama."""
import hashlib,json,subprocess
from pathlib import Path
from urllib.request import urlopen
import psutil
root=Path(__file__).parent
def run(*cmd):return subprocess.check_output(cmd,text=True).strip()
def info(route):return json.load(urlopen('http://127.0.0.1:11446/api/'+route,timeout=5))
source={str(p.as_posix()):hashlib.sha256(p.read_bytes()).hexdigest() for d in ('api','hospital','voice') for p in sorted(Path('services',d).iterdir()) if p.suffix in ('.py','.txt','.sql','.json')}
live=json.loads(run('docker','exec','vocura-api-1','python','-B','-c',"""import model_gate,dialogue_tools,os,httpx,json
endpoint=os.environ['OLLAMA_URL']
print(json.dumps(dict(api=model_gate.model(),dialogue=dialogue_tools.model(),endpoint=endpoint,
 env={k:os.environ.get(k) for k in ['MODEL_CONCURRENCY','MODEL_WAIT_SECONDS','MODEL_TIMEOUT_SECONDS','MODEL_TURN_SECONDS']},
 resident=[{k:m.get(k) for k in ('name','digest','size_vram','context_length')} for m in httpx.get(endpoint+'/api/ps').json()['models']])))"""))
assert live['api']==live['dialogue']=='qwen3.5:4b'
out=dict(base=run('git','rev-parse','HEAD'),branch=run('git','branch','--show-current'),
 ollama=info('version'),live=live,cores=psutil.cpu_count(),ram=psutil.virtual_memory().total,
 cpu=run('powershell.exe','-NoProfile','-Command','(Get-CimInstance Win32_Processor).Name'),
 tags=[m for m in info('tags')['models'] if m['name'] in ('qwen2.5:3b','qwen3.5:4b')],
 images={n:run('docker','image','inspect',n,'--format','{{.Id}}') for n in ('vocura-api','vocura-hospital','vocura-voice','postgres:16','livekit/livekit-server:v1.13.11')},
 source=source)
(root/'runtime.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
print(live)
