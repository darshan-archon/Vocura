"""Background jobs run in one API process at a time, and another takes over when it stops (leader.py)."""
import asyncio
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import psycopg

import leader


class LeaderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = "leader_" + uuid4().hex[:12]
        with psycopg.connect(autocommit=True) as db:
            db.execute("CREATE SCHEMA " + self.schema)
        self.addCleanup(self.drop)
        self.enterContext(patch.dict(os.environ, PGOPTIONS="-c search_path=" + self.schema))
        self.enterContext(patch.object(leader, "CHECK", 0.05))

    def drop(self):
        with psycopg.connect(autocommit=True) as db:
            db.execute("DROP SCHEMA " + self.schema + " CASCADE")

    async def test_one_leader_at_a_time_and_a_new_one_after_it_stops(self):
        runs = []

        def job(name):
            async def loop():
                runs.append(name)
                await asyncio.Event().wait()
            return loop

        first = asyncio.create_task(leader.hold_and_run([job("first")]))
        await asyncio.sleep(0.3)
        self.assertFalse(await leader.hold_and_run([job("second")]))  # someone else leads: returns at once
        self.assertEqual(runs, ["first"])
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        await asyncio.sleep(0.1)
        second = asyncio.create_task(leader.hold_and_run([job("second")]))
        await asyncio.sleep(0.3)
        self.assertEqual(runs, ["first", "second"])
        second.cancel()
        await asyncio.gather(second, return_exceptions=True)

    async def test_a_job_that_hangs_is_logged_once(self):
        self.enterContext(patch.object(leader, "STALE", 2))
        self.enterContext(patch.object(leader, "GRACE", 0))

        async def hangs():
            leader.passed(hangs)
            await asyncio.Event().wait()

        hangs.every = 0.05
        key = leader.name(hangs)
        with self.assertLogs("leader", "ERROR") as logged:
            task = asyncio.create_task(leader.hold_and_run([hangs]))
            await asyncio.sleep(1)
            self.assertIn(key, leader.since())
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(len(logged.output), 1)
        self.assertIn("has not completed a pass", logged.output[0])
        self.assertEqual(leader.since(), {})

    async def test_crashed_job_restarts_while_leader_stays_alive(self):
        running = asyncio.Event()
        starts = []
        async def flaky():
            starts.append(True)
            if len(starts) == 1:
                raise RuntimeError("synthetic crash")
            running.set()
            await asyncio.Event().wait()
        task = asyncio.create_task(leader.hold_and_run([flaky,asyncio.Event().wait]))
        try:
            await asyncio.wait_for(running.wait(), 3)
            self.assertEqual(len(starts), 2)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
