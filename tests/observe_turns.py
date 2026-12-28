"""Observe new synthetic turn commits without reading patient text."""
import json
import os
import time

import psycopg

assert __debug__ and os.environ["PGPASSWORD"].startswith("isolated-")
assert os.environ["LIVEKIT_API_KEY"] == "recovery"
with psycopg.connect(autocommit=True) as db:
    start, = db.execute("select clock_timestamp()").fetchone()
    seen = set()
    last = time.time()
    while time.time()-start.timestamp() < 210 and len(seen) < 6:
        rows = db.execute("""SELECT t.call_id,t.turn_id,t.ms,t.dialogue->'dispatch',t.dialogue->>'recovery',
                         s.stage, s.failures FROM turns t LEFT JOIN hospital_sessions s USING(call_id)
                         WHERE t.at >= %s ORDER BY at""", (start,)).fetchall()
        now = time.time()
        for call, turn, ms, dispatch, recovery, stage, errors in rows:
            if turn not in seen:
                seen.add(turn)
                print(json.dumps(dict(call=str(call), ready=now, poll_ms=round(1000*(now-last)),
                                      internal=ms, dispatch=dispatch, recovery=recovery, stage=stage,
                                      errors=errors)), flush=True)
        last = now
        time.sleep(.025)
