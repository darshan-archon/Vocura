"""Request limits that hold across every API process: counters in PostgreSQL, one row per key and time window.

Where each limit lives (defaults in brackets; every one is an environment variable):
  * new calls per browser (the caller page's random browser id)  CALLS_PER_DEVICE_PER_MINUTE [4]
  * new calls per public network address                          CALLS_PER_ADDRESS_PER_MINUTE [10]
  * new calls per private address behind a trusted proxy          CALLS_PER_PRIVATE_ADDRESS_PER_MINUTE [20]
  * all web calls that send no browser id, together               CALLS_WITHOUT_DEVICE_PER_MINUTE [6]
  * registry requests per address in 10 minutes                   REGISTRY_STARTS_PER_ADDRESS [30] (registry.py)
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

Behind a proxy every request comes from the proxy's address. Set TRUSTED_PROXIES (comma-separated addresses, CIDR ranges
or host names; compose sets the web container, `web`) to read the client address from X-Forwarded-For as that proxy
appends it. A private address read that way (local network, Docker gateway) has its own, roomier limit, because a whole
hospital may sit behind one. Requests straight from any other private address are not limited by address.
"""
import hashlib
import hmac
import ipaddress
import os
import socket
import time

from fastapi import HTTPException
from psycopg.rows import tuple_row

RESOLVE_SECONDS = 30  # a recreated container gets a new address
resolved = {}  # host name -> (good until, addresses)
REFUSED = "Too many calls from here in a short time. Please try again in a few minutes. If this is an emergency, call 112."


def setting(name, default):
    return int(os.environ.get(name, default))


def digest(kind, value):
    return kind + ":" + hmac.new(os.environ["SERVICE_TOKEN"].encode(), value.encode(), hashlib.sha256).hexdigest()[:32]


def hit(db, key, limit, seconds=60):
    """Count one request against `key` in the current window. True while within `limit`."""
    if limit <= 0:
        return True
    hits = db.cursor(row_factory=tuple_row).execute("""INSERT INTO rate_counters(key, window_start)
            VALUES (%s, date_bin(make_interval(secs => %s), now(), timestamptz '2000-01-01'))
        ON CONFLICT (key, window_start) DO UPDATE SET hits = rate_counters.hits + 1 RETURNING hits""",
                      (key, seconds)).fetchone()[0]
    return hits <= limit


def resolve(name):
    until, addresses = resolved.get(name, (0, ()))
    if until <= time.monotonic():
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(name, None)}
        except OSError:
            addresses = set()
        resolved[name] = (time.monotonic() + RESOLVE_SECONDS, addresses)
    return addresses


def trusted():
    """The networks whose proxies are believed about who they forward for."""
    networks = []
    for part in filter(None, (p.strip() for p in os.environ.get("TRUSTED_PROXIES", "").split(","))):
        try:
            networks.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            networks += [ipaddress.ip_network(address) for address in resolve(part)]
    return networks


def parse(text):
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def private(address):
    address = ipaddress.ip_address(address)
    return address.is_private or address.is_loopback


def client_address(request):
    """The caller's address, or None when it cannot be known (behind an untrusted proxy or a test client)."""
    peer = parse(request.client.host if request.client else "")
    if peer is None:
        return None
    networks = trusted()
    if any(peer in network for network in networks):
        for hop in reversed(request.headers.get("x-forwarded-for", "").split(",")):
            address = parse(hop.strip())  # the proxy appends: the rightmost hop it did not add itself is the client
            if address is None:
                return None
            if not any(address in network for network in networks):
                return str(address)
        return None
    return None if private(peer) else str(peer)


def calls_allowed(db, request, device="", caller="", channel="web"):
    """Raise 429 when this browser, address or phone number has started too many calls lately."""
    checks = []
    if device.strip():
        checks.append((digest("device", device.strip()), setting("CALLS_PER_DEVICE_PER_MINUTE", "4"), 60))
    elif channel == "web" and request.client and parse(request.client.host):  # no network peer: an in-process caller
        checks.append((digest("device", ""), setting("CALLS_WITHOUT_DEVICE_PER_MINUTE", "6"), 60))
    address = client_address(request)
    if address:
        limit = (setting("CALLS_PER_PRIVATE_ADDRESS_PER_MINUTE", "20") if private(address)
                 else setting("CALLS_PER_ADDRESS_PER_MINUTE", "10"))
        checks.append((digest("address", address), limit, 60))
    number = "".join(ch for ch in caller if ch.isdigit())[-10:]
    if len(number) == 10:
        checks.append((digest("phone", number), setting("CALLS_PER_NUMBER_PER_HOUR", "6"), 3600))
    for key, limit, seconds in checks:
        if not hit(db, key, limit, seconds):
            raise HTTPException(429, REFUSED, headers={"Retry-After": str(seconds)})


def forget(db):
    return db.execute("DELETE FROM rate_counters WHERE window_start < now() - interval '1 day'").rowcount
