"""Test-only metadata. Never run against reception or production records."""
import os,hashlib,json
import psycopg
if not (os.getenv("PGPASSWORD","").startswith("isolated-") and os.getenv("LIVEKIT_API_KEY")=="recovery"):
    raise SystemExit("Synthetic environment required")
with psycopg.connect() as db:
    for call,ms,d in db.execute("select call_id,ms,dialogue from turns where dialogue ? 'media' order by at"):
        print(json.dumps(dict(room_hash=hashlib.sha256(str(call).encode()).hexdigest()[:16],api_ms=ms,
            **{k:d[k] for k in ("author","language","mode","playback","runtime","media","topics","open","dispatch","recovery") if k in d})))
