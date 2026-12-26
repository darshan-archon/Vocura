"""Exercise a real abrupt budget-holder exit and natural lease expiry in tmpfs."""
from contextlib import ExitStack
from v3_lab import LAB, DB, FIXTURE, database, docker, ready, service, stop

CHECK = """
import asyncio, json, subprocess, sys, time
from fastapi.encoders import jsonable_encoder
from pathlib import Path
import psycopg
from provider_budget import Budget
from restricted_groq import Outcome

with psycopg.connect() as db:
    ddl = Path("schema.sql").read_text(encoding="utf8")
    start = ddl.index("CREATE TABLE IF NOT EXISTS groq_control")
    end = ddl.index(");", ddl.index("CREATE TABLE IF NOT EXISTS groq_attempts", start))+2
    db.execute(ddl[start:end])

child = '''
import asyncio, os
from provider_budget import Budget
ticket, error = asyncio.run(Budget(20,10,5,5,1).reserve("fixture"))
assert ticket and not error
os._exit(37)
'''
assert subprocess.run([sys.executable, "-B", "-c", child], timeout=15).returncode == 37
at = time.monotonic()
budget = Budget(20,10,5,5,1)
assert asyncio.run(budget.reserve("fixture")) == (None, "busy")
assert budget.status()["usage"][0]["active"] == 1
with psycopg.connect() as db:
    stale, remaining = db.execute("SELECT ticket, extract(epoch from expires-clock_timestamp()) FROM groq_attempts").fetchone()
assert 0 < remaining <= 10
time.sleep(float(remaining) + .1)
t, error = asyncio.run(budget.reserve("fixture"))
elapsed = round(1000*(time.monotonic()-at))
assert t and not error
assert not asyncio.run(budget.finish(stale, Outcome("answer")))
assert asyncio.run(budget.finish(t, Outcome("answer")))
assert asyncio.run(budget.reserve("fixture")) == (None,"quota")
usage=budget.status()["usage"][0]
assert (usage["active"],usage["reservations"],usage["expired"],usage["reserved_micro_usd"]) == (0,2,1,20)
print(json.dumps({"child_exit":37,"immediate":"busy","retry_ms_after_exit":elapsed,
                  "late_finish":False,"third":"quota","usage":jsonable_encoder(usage)}))
"""

if __name__ == "__main__":
    with ExitStack() as sandbox:
        docker("network","create","--internal",LAB)
        sandbox.callback(docker,"network","rm",LAB)
        docker("run","--pull=never","--rm","-d","--name",LAB+"-db","--network",LAB,"--network-alias","db",
               "--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",DB)
        sandbox.callback(stop, LAB+"-db")
        ready(LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        service("api",FIXTURE | {"PGDATABASE":database()}, "-c", CHECK)
