"""Only non-identifying provenance. Never emit caller or staff details."""
import hashlib
import os
import json
import psycopg

if not (os.getenv("VOCURA_ENV")=="staging" and os.getenv("LIVEKIT_API_KEY","").startswith("stage")):
    raise SystemExit("Synthetic stage required")
with psycopg.connect() as db:
    for call,ms,d in db.execute("SELECT call_id,ms,dialogue FROM turns WHERE dialogue ? 'media' ORDER BY at"):
        r=d.get("runtime",{})
        print(json.dumps(dict(room_hash=hashlib.sha256(str(call).encode()).hexdigest()[:16],
                              ms=ms,trace=r.get("trace"),release=r.get("release"),
                              media=d["media"],playback=d.get("playback"))))
