"""Stage the original harness, timing hook and follow-up scenarios."""
from pathlib import Path
import shutil

target=Path(__file__).resolve().parent
base=target.parent/'qwen_v2'
for p in base.iterdir():
    if p.suffix in ('.py','.ps1','.yaml') or p.name=='isolated.conf' or p.name=='fixture.pcm.json':
        if p.name=='fixture.pcm.json':
            if not (target/p.name).exists(): shutil.copyfile(p,target/p.name)
            continue
        (target/p.name).write_text(p.read_text(encoding='utf8').replace('qwen_v2',target.name),encoding='utf8')

with (target/'sitecustomize.py').open('a',encoding='utf8') as hook:
    hook.write((target/'timing_hook.py').read_text(encoding='utf8'))

with (target/'validate.ps1').open('a',encoding='utf8') as out:
    out.write("\ndocker exec \"vqbench$size-api-1\" python -B -u /bench/challenge.py |Out-File \"$base/challenge$size.jsonl\" -Encoding utf8\nif ($LASTEXITCODE){throw 'Challenge run failed'}\n")
