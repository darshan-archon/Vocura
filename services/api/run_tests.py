"""Every API test, in the surroundings the tests are written for, a few files at a time.

    python run_tests.py                          all files, both conversation engines
    python run_tests.py --engine legacy test_visits test_clinical

Run it inside an API container that has a PostgreSQL to use (tests/remediation/eval.compose.yaml starts both). Each
part gets a new, empty database that is dropped again afterwards; the database the server itself uses is never opened.
A running server's own settings (a connected hospital, sign-in switched off, low line limits, a real model) are left
out here, because they change what the product rightly does and would make sound tests fail.
"""
import argparse
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg

HERE = Path(__file__).parent
LEAVE_OUT = "HOSPITAL_API_URL", "HOSPITAL_API_KEY", "DEV_NO_PASSWORD", "VOCURA_DIALOGUE_MODEL"
SETTINGS = {"VOCURA_SECOND_LOOK": "off", "MAX_ACTIVE_CALLS": "500", "MAX_CALLS_PER_MINUTE": "10000", "CALLS_PER_ADDRESS_PER_MINUTE": "10000",
            "OLLAMA_URL": "http://127.0.0.1:9", "VOCURA_SPEAK": "off", "VOCURA_LISTEN": "off", "VOCURA_WARM": "0",
            "VOCURA_THINK_AHEAD": "off", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
PART = 25       # tests in one part, so that one long file does not hold everything up


def flat(suite):
    for one in suite:
        yield from flat(one) if isinstance(one, unittest.TestSuite) else (one,)


def child(module, part, parts):
    tests = list(flat(unittest.defaultTestLoader.loadTestsFromName(module)))
    size = -(-len(tests) // parts)
    result = unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(tests[part * size:(part + 1) * size]))
    sys.exit(not result.wasSuccessful())


def run(job):
    engine, module, part, parts = job
    name = "test_run_" + uuid4().hex
    with psycopg.connect(dbname="postgres", autocommit=True) as db:
        db.execute("CREATE DATABASE " + name)
    try:
        env = {k: v for k, v in os.environ.items() if k not in LEAVE_OUT}
        env |= SETTINGS | {"PGDATABASE": name, "VOCURA_CONVERSATION_ENGINE": engine}
        done = subprocess.run([sys.executable, __file__, "--child", module, str(part), str(parts)], cwd=HERE, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        ran = re.search(r"^Ran (\d+) tests? in ([\d.]+)s", done.stderr, re.M)
        return job, done.returncode == 0 and bool(ran), int(ran[1]) if ran else 0, done.stderr
    except subprocess.TimeoutExpired:
        return job, False, 0, "Stopped after ten minutes"
    finally:
        with psycopg.connect(dbname="postgres", autocommit=True) as db:
            db.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def main():
    if sys.argv[1:2] == ["--child"]:
        child(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("modules", nargs="*")
    ask.add_argument("--engine", choices=("legacy", "unified", "contextual"), action="append")
    ask.add_argument("--jobs", type=int, default=8)
    args = ask.parse_args()
    jobs = []
    for module in args.modules or sorted(p.stem for p in HERE.glob("test_*.py")):
        count = len(re.findall(r"^\s+(?:async )?def test_", (HERE / f"{module}.py").read_text(encoding="utf-8"), re.M))
        parts = max(1, -(-count // PART))
        jobs += [(count / parts, (engine, module, part, parts))
                 for engine in args.engine or ("legacy", "unified") for part in range(parts)]
    jobs.sort(key=lambda j: -j[0])
    began, bad, total = time.monotonic(), 0, {}
    with ThreadPoolExecutor(args.jobs) as pool:
        for (engine, module, *_), fine, ran, output in pool.map(run, [j for _, j in jobs]):
            total[engine] = total.get(engine, 0) + ran
            if not fine:
                bad += 1
                print(f"\n=== {module} ({engine})\n{output}", flush=True)
    for engine, ran in total.items():
        print(f"{engine}: {ran} tests")
    print(f"{'FAILED: ' + str(bad) + ' parts' if bad else 'OK'} in {time.monotonic() - began:.0f}s")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
