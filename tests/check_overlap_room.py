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
      VOCURA_VOICE_IDLE: ${VOCURA_VOICE_IDLE:-1}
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
            callers = [Caller(client, 'hi-IN') for _ in range(int(sys.argv[2]))]
            try:
                await asyncio.gather(*(caller.connect() for caller in callers))
                assert len({caller.call for caller in callers}) == len(callers)
                async def greeting(index, caller):
                    try:
                        await caller.hear('कराएँ', timeout=75)
                        print("Greeting", index, flush=True)
                    finally:
                        print("Participants/audio", index, len(caller.room.remote_participants),
                              len(caller.audio), flush=True)
                await asyncio.gather(*(greeting(i, c) for i, c in enumerate(callers)))
                await asyncio.sleep(.65)
                if sys.argv[1] == "directory":
                    await asyncio.gather(*(emit(c, data, "नेहा शाह.*अर्जुन मेहता", timeout=50) for c in callers))
                    assert not (await client.get('/api/staff/handoffs')).json()
                    print("PASS spoken Hindi directory, two doctor names and audio", flush=True)
                    return
                await asyncio.gather(*(emit(caller, data, '112', timeout=60) for caller in callers))
                desk = (await client.get('/api/staff/handoffs')).json()
                for caller in callers:
                    assert sum(r['call']==caller.call and r['urgency']=='Urgent' for r in desk)==1
                print('PASS overlapping warning, reply audio and urgent desk entry', attempt+1,
                      'concurrent rooms', len(callers), flush=True)
            finally:
                await asyncio.gather(*(caller.close() for caller in callers))

asyncio.run(probe())
"""


def run(live, callers=1, directory=False):
    if directory and live:
        raise SystemExit("Directory check is offline only")
    if live and callers != 1:
        raise SystemExit("Multiple rooms are offline only")
    project = "vocura-overlap-" + secrets.token_hex(5)
    env = dict(os.environ, VOCURA_TEST_SECRET=secrets.token_hex(32), VOCURA_VOICE_IDLE=str(callers))
    if not live:
        env["VOCURA_FREE_STT_KEY"] = ""
    elif not env.get("VOCURA_FREE_STT_KEY"):
        raise SystemExit("Free-only key required")
    env["VOCURA_FREE_STT_KEY_2"] = ""

    overlay = OVERRIDE
    if directory:
        overlay = overlay.replace(b"image: vocura-api", b"""image: vocura-api
    environment:
      HOSPITAL_API_URL: http://hospital:8100
      OLLAMA_URL: http://127.0.0.1:1""")

    def compose(*args, capture=False):
        cmd = ["docker", "compose", "--env-file", ".env", "-p", project, "-f", "tests/browser/recovery.compose.yaml",
               "-f", "tests/browser/offline.compose.yaml", "-f", "-", *args]
        return subprocess.run(cmd, check=True, cwd=ROOT, timeout=220, env=env, input=overlay,
                              stdout=subprocess.PIPE if capture else None).stdout

    voice = PiperVoice.load(model_directory() / "hi_IN-pratham-medium.onnx")
    data = (synthesize(voice, "आँखों की जाँच के लिए किस डॉक्टर को दिखाऊँ?") if directory
            else mix(synthesize(voice, "पापा बेहोश हो गए हैं।"), next(english())[1], 5))
    if not 0 < len(data) < 32000 * 8 or compose("ps", "-aq", capture=True).strip():
        raise SystemExit("Check fixture or isolated project")
    if live:
        with (CACHE / "overlap-room-v1.reserve").open("x") as out:
            out.write("15")
    try:
        compose("up", "-d", "--wait", "--pull", "never", "--no-build", "voice")
        subprocess.run(["docker","exec","-i",project+"-voice-1","python","-B","-u","-c",
                        PROBE, "live" if live else "directory" if directory else "offline", str(callers)], input=data, check=True, timeout=250)
        lines = compose("logs", "voice", capture=True)
        assert lines.count(b"Hybrid speech recognized via Saaras") == int(live)
        print("PASS provider success count", int(live))
    except subprocess.CalledProcessError:
        if not live:
            for line in compose("logs", "voice", capture=True).decode("utf8", errors="replace").splitlines():
                if any(mark in line for mark in ("ERROR", "WARNING", "register", "job request", "initialized",
                                                  "starting worker", "initializing process", "timeout", "failed")):
                    print(line[:195])
        raise
    finally:
        compose("down")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirmed-free-only", action="store_true")
    parser.add_argument("--callers", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--directory", action="store_true", help="Use a public Hindi directory question instead")
    args = parser.parse_args()
    run(args.confirmed_free_only, args.callers, args.directory)
