"""How long Vocura keeps what callers said.

After TRANSCRIPT_DAYS (default 30) the words of a call are removed: what the caller said and what reception replied,
the handoff summary and the staff write-up, and the greeting and request kept for a caller who called back. What
happened stays (times, steps, booking references, who handled it), so the Calls page still counts and lists the call.
Bookings live in the hospital system and are not touched. Backups keep older copies for BACKUP_KEEP days.
Runs every six hours from the API (worker), and on demand: `python retention.py`.
"""
import asyncio
import os
import logging

import psycopg

from reception import control_stream
import leader

REMOVED = "Removed after the retention period."


def days():
    return max(1, int(os.environ.get("TRANSCRIPT_DAYS", "30")))


def sweep(db, keep_days=None):
    """Remove the words of calls opened more than keep_days ago. Returns how many calls were cleared."""
    keep_days = keep_days or days()
    old = [row[0] for row in db.execute("""SELECT id FROM calls WHERE opened_at < now() - make_interval(days => %s)
        AND (welcome IS NOT NULL OR resume_request IS NOT NULL OR coalesce(intake_alias, '') <> ''
             OR EXISTS (SELECT 1 FROM turns t WHERE t.call_id = calls.id AND (t.said IS NOT NULL OR t.reply <> ''))
             OR EXISTS (SELECT 1 FROM handoffs h WHERE h.call_id = calls.id AND h.summary <> %s))""",
        (keep_days, REMOVED)).fetchall()]
    if old:
        db.execute("UPDATE turns SET said = NULL, reply = '', dialogue = NULL WHERE call_id = ANY(%s)", (old,))
        db.execute("""UPDATE handoffs SET summary = %s, context = '{}',
            resolution = CASE WHEN resolution IS NULL THEN NULL ELSE %s END WHERE call_id = ANY(%s)""",
                   (REMOVED, REMOVED, old))
        db.execute("UPDATE calls SET welcome = NULL, resume_request = NULL, intake_alias = '', relations = '{}' WHERE id = ANY(%s)", (old,))
        db.execute("DELETE FROM call_control WHERE call_id = ANY(%s)", (old,))      # its events go with it
        db.execute("DELETE FROM control_checks WHERE call_id = ANY(%s)", (old,))
    # Expire short-lived identity material independently of transcript retention.
    # A caller who hung up before staff answered still has to be rung: only their number stays, for a day at most.
    waiting = """EXISTS (SELECT 1 FROM handoffs h WHERE h.call_id=c.id AND h.ended_at > now()-interval '1 day'
        AND h.resolved_at IS NULL AND h.confirmed_at IS NULL) AND s.phone IS NOT NULL"""
    db.execute(f"""DELETE FROM hospital_sessions s USING calls c WHERE s.call_id=c.id
        AND coalesce(c.closed_at,c.opened_at) < now()-interval '2 hours' AND NOT ({waiting})""")
    db.execute("""UPDATE hospital_sessions s SET candidates=NULL, name=NULL, born=NULL, born_part=NULL, last_phone=NULL, intro=NULL, code_digest=NULL, recognition=NULL, draft_kind=NULL, request=NULL, move_reference=NULL
        FROM calls c WHERE s.call_id=c.id AND coalesce(c.closed_at,c.opened_at) < now()-interval '2 hours'""")
    db.execute("""UPDATE calls SET admission_digest=NULL,admission_body=NULL,browser_seen=NULL
        WHERE admission_digest IS NOT NULL AND closed_at<now()-interval '2 hours'""")
    # The number a phone call came from: long enough for staff to ring back the same day. An open call-back request has its own.
    db.execute("""UPDATE calls SET line_number=NULL WHERE line_number IS NOT NULL
        AND coalesce(closed_at,opened_at)<now()-interval '1 day'""")
    db.execute("""UPDATE calls SET device_digest=NULL WHERE device_digest IS NOT NULL
        AND coalesce(closed_at,opened_at)<now()-interval '2 hours'""")
    db.execute("""UPDATE handoff_archive SET episode=episode - ARRAY['summary','resolution','context','claim_session']
        WHERE handed_back_at < now()-make_interval(days=>%s)
        AND episode ?| ARRAY['summary','resolution','context','claim_session']""",(keep_days,))
    db.execute("DELETE FROM turn_traces WHERE at < now() - make_interval(days => %s)", (keep_days,))
    db.execute("DELETE FROM reception_events WHERE at < now() - make_interval(days => %s)", (keep_days,))
    db.execute("DELETE FROM shadow_checks WHERE at < now() - make_interval(days => %s)", (keep_days,))
    db.execute("DELETE FROM call_runtime WHERE updated_at < now() - make_interval(days => %s)", (keep_days,))
    db.execute("DELETE FROM call_memory WHERE updated_at < now() - make_interval(days => %s)", (keep_days,))
    control_stream.forget(db)
    db.execute("DELETE FROM account_checks WHERE until<now()")
    db.execute("DELETE FROM call_accounts WHERE expires_at<=now()")
    db.execute("""WITH over AS (DELETE FROM account_sessions WHERE expires_at<now() RETURNING subject)
        DELETE FROM account_patients p USING over WHERE p.subject=over.subject""")
    # Someone who is still to be reminded of a check-up months ahead stays known until then.
    expecting = " AND NOT EXISTS (SELECT 1 FROM checkins c WHERE c.phone=p.phone AND c.state='waiting')"
    db.execute("DELETE FROM whatsapp_people p WHERE heard_at<now()-interval '30 days'" + expecting)
    db.execute("DELETE FROM whatsapp_follows p WHERE created_at<now()-interval '30 days'" + expecting)
    db.execute("UPDATE whatsapp_people SET again=NULL WHERE (again->>'at')::float<extract(epoch FROM now())-172800")
    db.execute("UPDATE checkins SET said='[]' WHERE said<>'[]' AND answered_at < now() - make_interval(days => %s)", (keep_days,))
    db.execute("DELETE FROM checkins WHERE state<>'waiting' AND greatest(created_at,asked_at)<now()-interval '30 days'")
    db.execute("DELETE FROM whatsapp_told WHERE at<now()-interval '30 days'")
    db.execute("DELETE FROM whatsapp_calls WHERE at<now()-interval '1 day'")
    db.execute("DELETE FROM whatsapp_inbox WHERE at<now()-interval '2 days'")
    return len(old)


async def worker():
    while True:
        try:
            await asyncio.to_thread(run)
            leader.passed(worker)
        except psycopg.Error:
            logging.warning("Retention sweep failed. Retrying in five minutes")
            await asyncio.sleep(300)
            continue
        await asyncio.sleep(6 * 3600)


worker.every = 6 * 3600


def run():
    import callbacks
    import documents
    import limits
    with psycopg.connect() as db:
        cleared = sweep(db)
        callbacks.forget(db, days())  # notes on closed call-back requests (their phone numbers go when they close)
        limits.forget(db)  # request counters older than a day
    with psycopg.connect() as db:  # on its own: must never hold up the transcripts above
        documents.forget(db, days())  # simulated document files and requests; their audit rows stay for a year
    return cleared


if __name__ == "__main__":
    print("Calls cleared:", run())
