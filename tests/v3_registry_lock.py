"""Reproduce a test-fixture lock cycle without touching an application database."""
from contextlib import ExitStack
from v3_lab import LAB, DB, FIXTURE, database, docker, ready, service, stop

CHECK = b"""
import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
import psycopg

# Model only the relation locks of registry_mail.dispatch and RegistryTests.setUp.
module = ast.parse(Path("test_registry.py").read_text(encoding="utf8"))
setup = next(n for n in ast.walk(module) if isinstance(n, ast.FunctionDef) and n.name == "setUp")
current = [node.value for node in ast.walk(setup) if isinstance(node, ast.Constant)
           and isinstance(node.value, str) and "registry_" in node.value]
assert current == ["DELETE FROM registry_demo_mail", "DELETE FROM registry_requests"], current
with psycopg.connect(autocommit=True) as admin:
    admin.execute("CREATE TABLE registry_requests(id int primary key)")
    admin.execute("CREATE TABLE registry_demo_mail(request_id int references registry_requests)")
    for trial in range(4):
        old = trial == 0
        with psycopg.connect() as mail, psycopg.connect(autocommit=True) as fixture, ThreadPoolExecutor(1) as pool:
            for conn in (mail, fixture):
                conn.execute("SET statement_timeout='5s'")
                conn.execute("SET deadlock_timeout='500ms'")
            mail.execute("LOCK TABLE registry_demo_mail IN ROW EXCLUSIVE MODE")
            operations = ["TRUNCATE registry_requests, registry_demo_mail"] if old else current
            future = pool.submit(lambda: [fixture.execute(sql) for sql in operations])
            limit = time.monotonic()+3
            while not future.done() and time.monotonic()<limit:
                if admin.execute("SELECT cardinality(pg_blocking_pids(%s))", (fixture.info.backend_pid,)).fetchone()[0]:
                    break
                time.sleep(.005)
            cycle = False
            try:
                mail.execute("SELECT * FROM registry_requests")
            except psycopg.errors.DeadlockDetected:
                cycle = True
            finally:
                mail.rollback()
            try:
                future.result()
            except psycopg.errors.DeadlockDetected:
                cycle = True
            assert cycle == old, (trial, cycle)
            print("previous fixture" if old else "current fixture", "deadlock" if cycle else "completed")
"""

if __name__ == "__main__":
    with ExitStack() as sandbox:
        docker("network","create","--internal",LAB)
        sandbox.callback(docker,"network","rm",LAB)
        docker("run","--pull=never","--rm","-d","--name",LAB+"-db","--network",LAB,"--network-alias","db",
               "--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",DB)
        sandbox.callback(stop, LAB+"-db")
        ready(LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        # Use -c so a missing stdin attachment cannot turn this into an empty success.
        service("api",FIXTURE | {"PGDATABASE":database()}, "-c", CHECK.decode("utf8"))
        service("api",FIXTURE, "run_tests.py", "--jobs", "2", "test_registry")
