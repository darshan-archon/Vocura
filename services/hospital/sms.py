"""Hands queued texts to the hospital's SMS company. Off unless SMS_GATEWAY_URL is set, so the demo never texts anyone.

Each text is one POST of {"id", "to", "text"} with "Authorization: Bearer SMS_GATEWAY_TOKEN". Any 2xx answer means the
company has taken it; it reports "delivered" or "failed" later to POST /api/v1/messages/{id}/delivery, or at once with
{"status": ...} in its answer. A 4xx is final. No answer is tried again, up to five times, a little later each time.
The number and the words go to the company only, and are never written to a log.

Fast2SMS (docs/FAST2SMS.md) is the other way, used when FAST2SMS_KEY is set and SMS_GATEWAY_URL is not. It charges for
every part, so it sends booking news only, as one plain 160-letter text, only to the numbers in FAST2SMS_NUMBERS and at
most FAST2SMS_DAILY a day. Made-up patients have made-up numbers, and those belong to somebody: they are never texted.
One-time codes do not go this way, so it does not count as an SMS service for them (app.demo_verification)."""
import json
import logging
import os
import re
import unicodedata
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

TRIES = 5
FAST2SMS = "https://www.fast2sms.com/dev/bulkV2"
HELP = {412: " (the key is not right)", 416: " (no credit left)", 999: " (the account needs one recharge before texts can be sent this way)"}


def gateway():
    return bool(os.environ.get("SMS_GATEWAY_URL"))


def ready():
    return gateway() or bool(os.environ.get("FAST2SMS_KEY") and numbers())


def numbers():
    """The mobile numbers whose owners have agreed to be texted by this demo."""
    found = (re.sub(r"\D", "", part)[-10:] for part in os.environ.get("FAST2SMS_NUMBERS", "").split(","))
    return [number for number in found if len(number) == 10]


def short(hospital, kind, visit):
    """One SMS in plain letters: Hindi script would take three, and cost three. No department: a phone may be shared."""
    at = visit["starts"]
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    time = f"{at:%a} {at.day} {at:%b}, {at.hour % 12 or 12}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"
    room = f" Room {visit['room']}." if visit.get("room") and kind != "cancelled" else ""
    hi = visit.get("language") == "hi"
    said = {"confirmation": ("Visit pakki hai", "Visit confirmed"), "rescheduled": ("Visit ka naya samay", "Visit moved"),
            "waitlist": ("Pehle ka samay mil gaya", "Earlier time found"), "cancelled": ("Visit radd ho gayi", "Visit cancelled")}[kind][0 if hi else 1]
    body = f"{hospital}: {said}. {visit['doctor']}, {time}.{room} Ref {visit['reference']}."
    plain = unicodedata.normalize("NFKD", body).encode("ascii", "ignore").decode()
    return plain[:160]


def check():
    """A gateway address that would send patients' numbers in the clear is refused at start."""
    if not gateway():
        return
    url = urlsplit(os.environ.get("SMS_GATEWAY_URL", ""))
    if url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1", "sms"):
        raise SystemExit("SMS_GATEWAY_URL must be an https address.")


def post(message, phone, text):
    """The company's answer: 'taken', 'delivered', 'failed' or 'later'."""
    request = Request(os.environ["SMS_GATEWAY_URL"], method="POST", headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("SMS_GATEWAY_TOKEN", "")},
        data=json.dumps({"id": message, "to": "+91" + phone, "text": text}, ensure_ascii=False).encode())
    try:
        with urlopen(request, timeout=8) as answer:
            body = answer.read(2000)
    except HTTPError as exc:
        return "failed" if 400 <= exc.code < 500 and exc.code not in (408, 429) else "later"
    except (URLError, TimeoutError, OSError):
        return "later"
    try:
        status = json.loads(body).get("status")
    except (ValueError, AttributeError):
        status = None
    return status if status in ("delivered", "failed") else "taken"


def fast2sms(phone, text):
    """'taken' or 'failed'. Never asked twice: when no answer comes back the text may already have gone, and been paid for."""
    request = Request(FAST2SMS, method="POST", headers={"Content-Type": "application/json", "authorization": os.environ["FAST2SMS_KEY"]},
                      data=json.dumps({"route": "q", "message": text, "language": "english", "flash": 0, "numbers": phone}).encode())
    try:
        with urlopen(request, timeout=10) as answer:
            said = json.loads(answer.read(4000))
    except HTTPError as exc:
        try:
            said = json.loads(exc.read(4000))
        except (ValueError, OSError):
            said = {}
    except (TimeoutError, ValueError):
        return "taken"
    except (URLError, OSError) as exc:
        return "taken" if isinstance(getattr(exc, "reason", None), TimeoutError) else "failed"
    if isinstance(said, dict) and said.get("return") is True:
        return "taken"
    code = said.get("status_code") if isinstance(said, dict) else None
    logging.warning("Fast2SMS did not take a text: code %s%s", code if isinstance(code, int) else "unknown", HELP.get(code, ""))
    return "failed"


def send_booked(connect):
    """Fast2SMS: one round of booking news, within the day's number of texts."""
    sent, most = 0, int(os.environ.get("FAST2SMS_DAILY") or 5)
    while True:
        with connect() as db:
            # One claim at a time across running copies, so that the day's number is never passed.
            db.execute("SELECT pg_advisory_xact_lock(8131)")
            row = db.execute("""UPDATE messages SET tries=tries+1, handed_over_at=now()
                WHERE id=(SELECT id FROM messages WHERE status='queued' AND handed_over_at IS NULL AND short IS NOT NULL
                    AND phone=ANY(%s) AND created_at>now()-interval '1 hour' ORDER BY id LIMIT 1)
                  AND (SELECT count(*) FROM messages WHERE handed_over_at>now()-interval '24 hours')<%s
                RETURNING id, phone, short""", (numbers(), most)).fetchone()
        if not row:
            return sent
        if fast2sms(*row[1:]) == "failed":
            with connect() as db:
                db.execute("UPDATE messages SET status='failed', status_at=now() WHERE id=%s AND status='queued'", (row[0],))
        else:
            sent += 1


def send_due(connect):
    if not gateway():
        return send_booked(connect)
    return send_queued(connect)


def send_queued(connect):
    """One round. Each text is claimed before it is sent, so two running copies never send it twice."""
    sent = 0
    for _ in range(50):
        with connect() as db:
            row = db.execute("""UPDATE messages SET tries=tries+1, next_try=now() + tries * interval '30 seconds' + interval '30 seconds'
                WHERE id=(SELECT id FROM messages WHERE status='queued' AND handed_over_at IS NULL AND tries<%s AND next_try<=now()
                    AND created_at > now() - CASE kind WHEN 'verification' THEN interval '5 minutes' ELSE interval '1 day' END
                    ORDER BY kind<>'verification', id LIMIT 1 FOR UPDATE SKIP LOCKED)
                RETURNING id, phone, body, tries""", (TRIES,)).fetchone()
        if not row:
            return sent
        message, phone, text, tries = row
        how = post(message, phone, text)
        with connect() as db:
            if how in ("delivered", "failed") or how == "later" and tries >= TRIES:
                db.execute("UPDATE messages SET status=%s, status_at=now(), handed_over_at=now() WHERE id=%s AND status='queued'",
                           ("delivered" if how == "delivered" else "failed", message))
            elif how == "taken":
                db.execute("UPDATE messages SET handed_over_at=now() WHERE id=%s", (message,))
        sent += how in ("taken", "delivered")
        if how == "later":
            logging.warning("The SMS company did not take a text; it will be tried again")
            return sent
    return sent
