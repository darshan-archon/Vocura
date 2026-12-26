# The last five calls of the 2.0-S lab: which engine answered and how they ended. No names or numbers.
import psycopg
with psycopg.connect() as db:
    print("started (IST)  engine          turns  booked for         staff asked because")
    for r in db.execute("""SELECT to_char(c.opened_at AT TIME ZONE 'Asia/Kolkata','DD Mon HH24:MI'),
        coalesce(r.engine||CASE WHEN r.natural_replies THEN '+natural' ELSE '' END,'legacy'), (SELECT count(*) FROM turns t WHERE t.call_id=c.id),
        coalesce((SELECT data->>'slot' FROM call_events e WHERE e.call_id=c.id AND kind='booking.succeeded' ORDER BY seq DESC LIMIT 1),'-'),
        coalesce((SELECT data->>'reason' FROM call_events e WHERE e.call_id=c.id AND kind='handoff.requested' ORDER BY seq DESC LIMIT 1),'-')
        FROM calls c LEFT JOIN call_runtime r ON r.call_id=c.id ORDER BY c.opened_at DESC LIMIT 5""").fetchall():
        print(f"{r[0]:14} {r[1]:15} {r[2]:5}  {r[3]:18} {r[4]}")
