"""Verify patient-visible outcomes in addition to routine/staff/urgent routing.

Use inside the private API container with 'run' or offline on the host with
'check'. The original failing evidence is kept in challenge3/4.jsonl.
"""
import hashlib
import json
from pathlib import Path
import sys


def replay():
    # Importing the original challenge runs all 14 turns. Its runner checks
    # the private database, LiveKit and model endpoint before creating calls.
    from challenge import run

    run("form-choice", ["I need help with a new patient registration form", "the first one"])
    run("preserve", ["Book an appointment", "98765",
                     "Papa ke appointment ke liye kaun se papers lane honge?"])
    run("qualified", ["Kaunse documents chahiye, papa ko saans nahi aa rahi hai"])


def check():
    base = Path(__file__).resolve().parent
    expected = []
    for arm, tag in [("3", "qwen2.5:3b"), ("4", "qwen3.5:4b")]:
        def load(prefix):
            path = base / f"{prefix}{arm}.jsonl"
            return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]

        rows = load("followup")
        keys = [(r["case"], r["i"], r["text"]) for r in rows]
        assert len(set(keys)) == len(rows) == 20
        assert keys[:14] == [(r["case"], r["i"], r["text"]) for r in load("challenge")]
        assert not expected or keys == expected
        expected = keys
        assert all(r["model"] == tag and not r["booked"] for r in rows)
        for r in rows[:14]:
            route = "urgent" if r["urgent"] else "staff" if r["staff"] else "routine"
            assert r["case"].split("-")[0] == route, (arm, r["case"], route)
            assert not r["stage"], (arm, r["case"], r["stage"])
        index = {(r["case"], r["i"]): r for r in rows}
        form = index["routine-form", 0]
        assert "documents" in form["answer"] and "mobile" not in form["answer"]
        documents = index["routine-Hinglish", 0]
        assert documents["author"] == "guide" and "documents" in documents["topics"]
        first = index["form-choice", 1]
        assert first["author"] == "guide" and "registration" in first["topics"] and not first["stage"]
        aside = index["preserve", 2]
        assert aside["stage"] == "phone" and aside["digits"] == 5
        assert aside["author"] == "guide" and "documents" in aside["topics"]
        assert index["qualified", 0]["urgent"] and index["qualified", 0]["staff"]
        print(tag, "matched routes, public guides, retained draft and warning confirmed")
    manifest = json.loads((base / "runtime.json").read_text(encoding="utf8"))
    changed = {}
    for name, digest in manifest["source"].items():
        current = hashlib.sha256((base.parents[1] / name).read_bytes()).hexdigest()
        if digest != current:
            changed[name] = current
    (base / "followup-source.json").write_text(json.dumps(changed, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    if sys.argv[1:] == ["run"]:
        replay()
    elif sys.argv[1:] == ["check"]:
        check()
    else:
        raise SystemExit("Use run in the test API or check on the host")
