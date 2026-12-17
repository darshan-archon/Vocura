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
