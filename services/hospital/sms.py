"""Hands queued texts to the hospital's SMS company. Off unless SMS_GATEWAY_URL is set, so the demo never texts anyone.

Each text is one POST of {"id", "to", "text"} with "Authorization: Bearer SMS_GATEWAY_TOKEN". Any 2xx answer means the
company has taken it; it reports "delivered" or "failed" later to POST /api/v1/messages/{id}/delivery, or at once with
{"status": ...} in its answer. A 4xx is final. No answer is tried again, up to five times, a little later each time.
The number and the words go to the company only, and are never written to a log."""
import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

TRIES = 5


def ready():
    return bool(os.environ.get("SMS_GATEWAY_URL"))


def check():
    """A gateway address that would send patients' numbers in the clear is refused at start."""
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


def send_due(connect):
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
