"""Two concurrent synthetic worker processes. No media or vendor connection."""
import asyncio
import json
import os
import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock
import httpx
from worker import Receptionist

assert os.environ["SERVICE_TOKEN"]=="synthetic-test-only"
async def run():
    async with httpx.AsyncClient(trust_env=False) as client:
        agent=Receptionist(NS(name=sys.argv[1],remote_participants={}),"en-IN",Mock())
        await agent.claim(client)
        assert agent.epoch
        print(json.dumps(dict(epoch=agent.epoch)),flush=True)
        if sys.argv[2]=="old":
            await asyncio.sleep(120)


asyncio.run(run())
