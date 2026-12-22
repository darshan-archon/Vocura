"""Generate isolated runner scripts using the existing benchmark safety guards."""
from pathlib import Path

here = Path(__file__).resolve().parent
original = here.parent / "qwen_v2"
for name in ("start.ps1","stack.ps1","stop.py","grab.py","run.py","sitecustomize.py","overlay.yaml","isolated.conf","monitor.py"):
    text = (original/name).read_text(encoding="utf8").replace("qwen_v2","context_eval")
    text = text.replace('"3","4"', '"3","7"').replace("qwen3.5:4b","qwen2.5:7b").replace("('3','4')","('3','7')")
    if name=="start.ps1":
        # Check the private endpoint from the host. A running application
        # container is not a prerequisite for the evaluation.
        text=text.split("docker exec vocura-api-1")[0] + (
            "Invoke-RestMethod http://127.0.0.1:11446/api/version -TimeoutSec 5\n")
    if name=="overlay.yaml":
        text = text.replace("      VOCURA_MODEL:", "      VOCURA_CONVERSATION_ENGINE: ${ENGINE:-contextual}\n      VOCURA_MODEL:")
    if name=="run.py":
        text = text.replace('"context_ms",','"contract","repaired","expects","topics","mode","language","context_ms",')
        text = text.replace('name=="new" and i>=8','name in ("new","book-hi","book-mix") and i>=8')
    if name=="monitor.py":
        text=text.replace("'run' if phase=='api'", "'matrix' if phase=='api'")
    (here/name).write_text(text,encoding="utf8")
