"""Write the V25 candidate's release manifest: source revision, working-tree state, file hashes, engine settings.

usage: python tests/v25/manifest.py [out.json]
Reads files only; changes nothing in git. The manifest names the base commit and marks the tree dirty, because
the candidate is uncommitted work on charan's-branch.
"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = sorted(
    [p for p in (ROOT / "services/api").glob("*.py") if not p.name.startswith("test_")]
    + [ROOT / "services/api/schema.sql", ROOT / "services/api/hindi_replies.txt"]
    + sorted((ROOT / "services/hospital").glob("*.py")) + [ROOT / "services/hospital/schema.sql"]
    + [ROOT / "apps/web/staff/Calls.tsx", ROOT / "apps/web/styles/staff.css"]
    + sorted((ROOT / "tests/v25").glob("*.json")) + [ROOT / "tests/v25/run_v25.py"])


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests/v25/results/manifest.json"
    changed = [line[3:] for line in git("status", "--porcelain").splitlines()]
    body = {
        "made": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "base_commit": git("rev-parse", "HEAD"),
        "dirty": bool(changed),
        "uncommitted_paths": len(changed),
        "engine": {"VOCURA_CONVERSATION_ENGINE": "unified", "VOCURA_COMPOSE": "exact", "VOCURA_CONVERSE": "model",
                   "rollback": "VOCURA_CONVERSATION_ENGINE=contextual"},
        "model": "qwen2.5:3b (Ollama, one model for plan, screen, long-tail replies)",
        "files": {str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in FILES if p.exists()},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, indent=1))
    print(out, len(body["files"]), "files", "dirty" if body["dirty"] else "clean", body["base_commit"][:7])


if __name__ == "__main__":
    main()
