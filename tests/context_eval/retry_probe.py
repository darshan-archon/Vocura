"""Offline counterfactual only. Never play these drafts or execute any selected topics."""
import adaptive as a
import httpx
import json
from pathlib import Path
import sys

source = Path("/tmp/adaptive-"+sys.argv[1]+".jsonl")
base = a.contextual.SYSTEM
for i, line in enumerate(source.read_text().splitlines()):
    r = json.loads(line)
    if not r.get("reject") and len(r["attempts"]) < 2:
        continue
    a.attempts.clear()
    def once(*args):
        if a.attempts:
            raise ValueError("Single trial exhausted")
        return a.trace(*args)
    a.dialogue_tools.draft = once
    a.details.clear()
    a.contextual.SYSTEM = base + (
        " Correction: the previous draft did not pass. Ask one short question, no introduction, "
        "about the caller's goal. Under ten words. No claims, advice or private information.")
    with a.model_gate.turn_budget(12):
        try:
            a.inspect(r["input"], r["evidence"])
        except (ValueError, KeyError, TypeError, httpx.HTTPError):
            pass
    print(json.dumps(dict(i=i, attempts=a.attempts, accepted=a.details.get("accepted"),
                          reject=a.details.get("reject")),ensure_ascii=False),flush=True)
