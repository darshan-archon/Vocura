"""Join a local series by its room hashes. Restricted to our synthetic field stage."""
import os
import hashlib
import json
import re
import sys

import psycopg

rooms=set(sys.argv[1:])
if not (os.getenv("VOCURA_ENV")=="staging" and os.getenv("LIVEKIT_API_KEY","").startswith("stage")
        and 0<len(rooms)<=10 and all(re.fullmatch("[a-f0-9]{16}",r) for r in rooms)):
    raise SystemExit("Expected synthetic field run")
with psycopg.connect() as db:
    for (call,) in db.execute("SELECT id FROM calls"):
        room=hashlib.sha256(str(call).encode()).hexdigest()[:16]
        if room not in rooms:
            continue
        for said,ms,d in db.execute("SELECT said,ms,dialogue FROM turns WHERE call_id=%s ORDER BY at",(call,)):
            # Already redacted as part of the staff transcript. These are synthetic rooms.
            print(json.dumps(dict(room_hash=room,said=said,api_ms=ms,
                **{k:d[k] for k in ("author","language","mode","runtime","playback","media","topics",
                                     "open","dispatch","recovery","plan") if k in d})))
