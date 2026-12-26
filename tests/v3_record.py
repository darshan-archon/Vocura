"""Record only a successful isolated run. No hand-assembled or partially written results."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests/evidence"


def save(path, content):
    if path.exists():
        raise FileExistsError(path)
    with tempfile.NamedTemporaryFile(dir=OUT, delete=False) as f:
        f.write(content.encode("utf-8"))
        temp=Path(f.name)
    try:
        os.link(temp,path)
    finally:
        temp.unlink()


def run(group, name, hosted=False):
    assert group in ("D","E","F","G","H","I","J","K","sustained","route-compare","route-load","qwen-load")
    assert name.replace("_","").isalnum()
    dataset = OUT / "heldout" / (group+".json")
    kind = "blind" if len(group)==1 else "qwen-load" if group=="sustained" else group
    ext = ".jsonl" if kind=="blind" else ".json"
    path = OUT / (name+ext)
    if path.exists():
        raise FileExistsError(path)
    env = dict(os.environ,V3_DATASET=str(dataset),V3_PUBLIC_MOCK=str(int(hosted)))
    env["V3_SUSTAINED"]=str(int(group=="sustained"))
    env.pop("GROQ_API_KEY",None)
    before=time.time()
    process=subprocess.run([sys.executable,"-B","-X","utf8","tests/v3_lab.py",kind],
                     cwd=ROOT,env=env,check=True,capture_output=True,encoding="utf-8")
    lines=[line for line in process.stdout.splitlines() if line.startswith('{"dispatches"')]
    rows=[json.loads(line) for line in lines]
    if kind=="blind":
        cases=json.loads(dataset.read_text(encoding="utf-8"))
        expected={(c["id"],i):t["text"] for c in cases for i,t in enumerate(c["turns"])}
        assert len(expected)==len(rows)
        assert {(r["blind_id"],r["position"]):r["text"] for r in rows}==expected
        content="\n".join(lines)+"\n"
    else:
        assert len(rows)=={"route-compare":30,"route-load":8,"qwen-load":4,"sustained":12}[group]
        content=json.dumps(rows,ensure_ascii=False,indent=2)+"\n"
    save(path,content)
    print(name,len(rows),"sha256",hashlib.sha256(path.read_bytes()).hexdigest(),
          "seconds",round(time.time()-before),flush=True)
    if kind=="blind" and (OUT/"key"/dataset.name).exists():
        import v3_blind
        results=v3_blind.evaluate(group,path)
        save(OUT/(name+"_scores.json"),json.dumps(results,ensure_ascii=False,indent=2)+"\n")
        print(results["summaries"]["all"],flush=True)


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2],sys.argv[3:]==["mock"])
