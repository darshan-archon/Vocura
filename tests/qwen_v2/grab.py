"""Read only anonymized voice turns in the synthetic test database."""
import json, psycopg,os
assert __debug__ and os.environ["PGPASSWORD"].startswith("isolated-") and os.environ["LIVEKIT_API_KEY"]=="recovery"
with psycopg.connect() as db:
    for said,reply,ms,at,d in db.execute("""select said,reply,ms,at,dialogue from turns
            where dialogue->>'channel'='voice' order by at"""):
        print(json.dumps(dict(said=said,reply=reply,internal=ms,at=at.timestamp(),
            **{k:v for k,v in d.items() if k in ('author','recovery','dispatch','playback') or k.startswith('playback_')}),
            ensure_ascii=False))
