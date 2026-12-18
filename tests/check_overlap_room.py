"""Isolated LiveKit overlap test with a synthetic warning and one verified reader."""
import argparse
import os
import secrets
import subprocess

from check_indian_speech import CACHE, ROOT, english, mix
from local_speech import PiperVoice, model_directory
from stress_local_speech import synthesize


OVERRIDE = b"""
services:
  api:
    image: vocura-api
  hospital:
    image: vocura-hospital
  voice:
    image: vocura-voice
    environment:
      STT_PROVIDER: hybrid
      VOCURA_FREE_STT_KEY: ${VOCURA_FREE_STT_KEY:-}
      VOCURA_FREE_STT_SECONDS: "15"
      VOCURA_FREE_STT_DB: /tmp/overlap.sqlite
      LOCAL_HINDI_MODEL: indic
      VOCURA_HYBRID_AUTO_EN: "1"
"""

PROBE = """
import asyncio, httpx, sqlite3, sys
from check_local_room import Caller, emit

async def probe():
    data = sys.stdin.buffer.read()
    async with httpx.AsyncClient(base_url='http://api:8000', timeout=20) as client:
        for attempt in range(2 if sys.argv[1]=='live' else 1):
            if attempt:
                with sqlite3.connect('/tmp/overlap.sqlite') as db:
                    seconds, = db.execute('SELECT seconds FROM usage WHERE id=1').fetchone()
                    assert 0 < seconds < 15
                    print('Cloud reservation', seconds)
                    db.execute('UPDATE usage SET seconds=15 WHERE id=1')
            caller = Caller(client, 'hi-IN')
            try:
                await caller.connect()
                await caller.hear('कराएँ',timeout=60)
                await asyncio.sleep(.65)
                await emit(caller,data,'112',timeout=45)
                desk = (await client.get('/api/staff/handoffs')).json()
                assert any(r['call']==caller.call and r['urgency']=='Urgent' for r in desk)
                print('PASS overlapping warning, reply audio and urgent desk entry',attempt+1,flush=True)
            finally:
                await caller.close()

asyncio.run(probe())
"""


def run(live):
    project = "vocura-overlap-" + secrets.token_hex(5)
    env = dict(os.environ, VOCURA_TEST_SECRET=secrets.token_hex(32))
    if not live:
        env["VOCURA_FREE_STT_KEY"] = ""
    elif not env.get("VOCURA_FREE_STT_KEY"):
        raise SystemExit("Free-only key required")
    env["VOCURA_FREE_STT_KEY_2"] = ""

    def compose(*args, capture=False):
        cmd = ["docker", "compose", "--env-file", ".env", "-p", project, "-f", "tests/browser/recovery.compose.yaml",
               "-f", "tests/browser/offline.compose.yaml", "-f", "-", *args]
        return subprocess.run(cmd, check=True, cwd=ROOT, timeout=220, env=env, input=OVERRIDE,
                              stdout=subprocess.PIPE if capture else None).stdout

    voice = PiperVoice.load(model_directory() / "hi_IN-pratham-medium.onnx")
    data = mix(synthesize(voice, "पापा बेहोश हो गए हैं।"), next(english())[1], 5)
    if not 0 < len(data) < 32000 * 8 or compose("ps", "-aq", capture=True).strip():
        raise SystemExit("Check fixture or isolated project")
    if live:
        with (CACHE / "overlap-room-v1.reserve").open("x") as out:
            out.write("15")
    try:
        compose("up", "-d", "--wait", "--pull", "never", "--no-build", "voice")
        subprocess.run(["docker","exec","-i",project+"-voice-1","python","-B","-u","-c",
                        PROBE, "live" if live else "offline"], input=data, check=True, timeout=250)
        lines = compose("logs", "voice", capture=True)
        assert lines.count(b"Hybrid speech recognized via Saaras") == int(live)
        print("PASS provider success count", int(live))
    finally:
        compose("down")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmed-free-only", action="store_true")
    run(parser.parse_args().confirmed_free_only)
