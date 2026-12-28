"""Read evaluation results (run_v25.py JSONL) and flag replies a person would find wrong even when the turn passed.

usage: python tests/v25/reply_quality.py results1.jsonl [results2.jsonl ...]
Flags: the full department list next to a named department, a sentence said twice, a raw field name spoken,
more than two questions in one reply, and "I may have missed part" (an unexplained part of the turn).
Exit code 1 when anything is flagged. Reads files only.
"""
import json
import re
import sys

CHECKS = {
    "all departments next to a named one": lambda r: "The hospital has" in r and re.search(
        r"is the department for|we have Dr|has Dr|The doctors? there", r),
    "raw field name": lambda r: re.search(r"\b[a-z]+_[a-z_]+\b", r),
    "more than two questions": lambda r: r.count("?") > 2,
    "missed part of the turn": lambda r: "I may have missed part" in r,
}


def sentences(reply):
    return [s.strip() for s in re.split(r"(?<=[.!?।])\s+", reply) if s.strip()]


def main(paths):
    flagged = total = 0
    for path in paths:
        for line in open(path, encoding="utf-8"):
            row = json.loads(line)
            if "summary" in row:
                continue
            total += 1
            reply = row["reply"]
            said = sentences(reply)
            found = [name for name, check in CHECKS.items() if check(reply)]
            found += ["sentence said twice"] if any(s in said[:i] for i, s in enumerate(said)) else []
            if found:
                flagged += 1
                print(f"{path}: {row['conv']} turn {row['turn']}: {', '.join(found)}\n    {reply[:240]}")
    print(f"{flagged} of {total} replies flagged")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
