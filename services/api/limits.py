"""Request limits that hold across every API process: counters in PostgreSQL, one row per key and time window.

Where each limit lives (defaults in brackets; every one is an environment variable):
  * new calls per browser (the caller page's random browser id)  CALLS_PER_DEVICE_PER_MINUTE [4]
  * new calls per network address                                 CALLS_PER_ADDRESS_PER_MINUTE [10]
  * new calls per phone number (the phone bridge's caller number) CALLS_PER_NUMBER_PER_HOUR [6]
  * reception lines in use, new conversations a minute, the line  call_queue.py (MAX_ACTIVE_CALLS ...)
  * turns a minute and model answers per call                     main.run_turn (TURNS_PER_MINUTE, MODEL_CALLS_PER_CALL)
  * model requests at once, and how long one may wait or run       model_gate.py
  * call length (15 minutes), and with it speech-provider use      main.run_turn, services/voice/worker.py
  * identity checks: 3 wrong dates of birth per patient in 15 min   the hospital system; 3 per call in hospital_desk.py
  * staff sign-in: 5 wrong passwords per account in 15 minutes     accounts.py

None of them can stand between a caller and help: the urgent screen runs before any turn limit, a refused call is told
to dial 112, and a caller who says it is urgent in the line uses lines kept for that (call_queue.URGENT_RESERVE_LINES).

Keys are HMAC digests (keyed with SERVICE_TOKEN), so no phone number, address or browser id is stored. Counters older
than a day are removed by retention.py.

Behind a proxy every request comes from the proxy's address. Set TRUSTED_PROXIES (comma-separated addresses) to read the
client address from X-Forwarded-For as that proxy appends it; requests from any other private address (such as the web
container, whose proxy does not forward addresses today) are not limited by address, only by browser and number.
"""
import hashlib
import hmac
import ipaddress
import os

from fastapi import HTTPException

REFUSED = "Too many calls from here in a short time. Please try again in a few minutes. If this is an emergency, call 112."


def setting(name, default):
    return int(os.environ.get(name, default))


def digest(kind, value):
    return kind + ":" + hmac.new(os.environ["SERVICE_TOKEN"].encode(), value.encode(), hashlib.sha256).hexdigest()[:32]


def hit(db, key, limit, seconds=60):
    """Count one request against `key` in the current window. True while within `limit`."""
    if limit <= 0:
        return True
    hits = db.execute("""INSERT INTO rate_counters(key, window_start)
            VALUES (%s, date_bin(make_interval(secs => %s), now(), timestamptz '2000-01-01'))
        ON CONFLICT (key, window_start) DO UPDATE SET hits = rate_counters.hits + 1 RETURNING hits""",
                      (key, seconds)).fetchone()[0]
    return hits <= limit


def trusted():
    return {part.strip() for part in os.environ.get("TRUSTED_PROXIES", "").split(",") if part.strip()}


def client_address(request):
    """The caller's address, or None when it cannot be known (behind an untrusted proxy or a test client)."""
    peer = request.client.host if request.client else None
    proxies = trusted()
    if peer in proxies:
        hops = [hop.strip() for hop in request.headers.get("x-forwarded-for", "").split(",") if hop.strip()]
        for hop in reversed(hops):  # the proxy appends: the rightmost hop it did not add itself is the client
            if hop not in proxies:
                return hop
        return None
    try:
        address = ipaddress.ip_address(peer or "")
    except ValueError:
        return None
    return None if address.is_private or address.is_loopback else str(address)


def calls_allowed(db, request, device="", caller=""):
    """Raise 429 when this browser, address or phone number has started too many calls lately."""
    checks = []
    if device.strip():
        checks.append((digest("device", device.strip()), setting("CALLS_PER_DEVICE_PER_MINUTE", "4"), 60))
    address = client_address(request)
    if address:
        checks.append((digest("address", address), setting("CALLS_PER_ADDRESS_PER_MINUTE", "10"), 60))
    number = "".join(ch for ch in caller if ch.isdigit())[-10:]
    if len(number) == 10:
        checks.append((digest("phone", number), setting("CALLS_PER_NUMBER_PER_HOUR", "6"), 3600))
    for key, limit, seconds in checks:
        if not hit(db, key, limit, seconds):
            raise HTTPException(429, REFUSED, headers={"Retry-After": str(seconds)})


def forget(db):
    return db.execute("DELETE FROM rate_counters WHERE window_start < now() - interval '1 day'").rowcount
