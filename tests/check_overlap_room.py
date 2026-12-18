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
      # Each room has its own process. Leave CPU time for LiveKit and other rooms.
      OMP_NUM_THREADS: "2"
      OMP_WAIT_POLICY: PASSIVE
      OPENBLAS_NUM_THREADS: "1"
      VOCURA_HYBRID_AUTO_EN: "1"
"""

PROBE = """
import asyncio, httpx, sqlite3, sys
from check_local_room import Caller, emit, pcm16
from pathlib import Path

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
            mixed = sys.argv[1] == "mixed"
            english = sys.argv[1] == "english"
            callers = [Caller(client, "en-IN" if english or (mixed and i % 2) else "hi-IN")
                       for i in range(int(sys.argv[2]))]

            def urgent(index):
                return not (english or mixed) or index % 2 == 0

            started = asyncio.get_running_loop().time()
            try:
                # Use the same remote-audio clock as reply_start to distinguish
                # time to first audio from time to hear the full welcome.
                for caller in callers:
                    caller.input_end = started
                await asyncio.gather(*(caller.connect() for caller in callers))
                assert len({caller.call for caller in callers}) == len(callers)
                async def greeting(index, caller):
                    try:
                        await caller.hear('कराएँ' if caller.language == "hi-IN" else "at any time", timeout=75)
                        print("Greeting", index, "first", round(caller.reply_start - started, 2),
                              "complete", round(asyncio.get_running_loop().time() - started, 2), flush=True)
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
                async def speak(index, caller):
                    warning = urgent(index)
                    audio = (data if caller.language == "hi-IN" else
                             pcm16("/browser/urgent.wav" if warning else "/browser/ask.wav"))
                    await emit(caller, audio, "112" if warning else "confirm to book", timeout=60)
                    print("Reply onset", index, caller.language, round(caller.reply_start - caller.input_end, 3),
                          flush=True)

                await asyncio.gather(*(speak(i, caller) for i, caller in enumerate(callers)))
                desk = (await client.get('/api/staff/handoffs')).json()
                for i, caller in enumerate(callers):
                    rows = [row for row in desk if row["call"] == caller.call]
                    if urgent(i):
                        assert len(rows) == 1 and rows[0]["urgency"] == "Urgent"
                    else:
                        assert not rows
                peak = Path("/sys/fs/cgroup/memory.peak")
                if peak.exists():
                    print("Container peak MiB", int(peak.read_text()) // 2**20, flush=True)
                print('PASS', sys.argv[1], 'reply audio and correct per-room staff routing', attempt+1,
                      'concurrent rooms', len(callers), flush=True)
            finally:
                await asyncio.gather(*(caller.close() for caller in callers))

asyncio.run(probe())
"""


def run(live, callers=1, directory=False, mixed=False, english_only=False):
    if english_only and (live or directory or mixed):
        raise SystemExit("English fixtures require offline mode without --directory or --mixed")
    if mixed and (live or directory or callers < 2):
        raise SystemExit("Mixed rooms require 2+ callers, offline only, without --directory")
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
        mode = "live" if live else "directory" if directory else "mixed" if mixed else "offline"
        if english_only:
            mode = "english"
        subprocess.run(["docker","exec","-i",project+"-voice-1","python","-B","-u","-c",
                        PROBE, mode, str(callers)], input=data, check=True, timeout=250)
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
    parser.add_argument("--mixed", action="store_true", help="Alternate Hindi overlapping warnings and English bookings")
    parser.add_argument("--english", action="store_true", help="Alternate English warnings and bookings")
    args = parser.parse_args()
    run(args.confirmed_free_only, args.callers, args.directory, args.mixed, args.english)
