"""The API's end of the control link: a voice worker hears at once who may speak (docs/v2s/M7-DESIGN.md).

`control_outbox` has one row per call and transaction that changed a control fact, written by triggers in that same
transaction. The number of a call's rows is its revision, the number of `owner` rows its ownership epoch. NOTIFY only
wakes the sender: every look reads the table.
"""
import asyncio
import json
import logging
import os
import time
from hmac import compare_digest
from uuid import UUID

import psycopg
from starlette.websockets import WebSocket, WebSocketDisconnect

PUSH = os.environ.get("V2S_CONTROL_PUSH", "0") == "1"
PATH = "/internal/v2/calls/{call}/control"
PROTOCOL = "vocura.control.2"
# Everything about control that the poll reports, except `welcome` and `firstTime`: the opening is said once.
FACTS = ("phase", "status", "confirmed", "urgentRecorded", "language", "awaiting_digits", "conversational",
         "reviewFirst", "cloudAllowed")
CLOSED, REPLACED, MALFORMED, SILENT, AGAIN = 4000, 4001, 4002, 4003, 4004
GONE, FAILED = 1000, 1011
UNDECIDED = -1  # never sent
HEARTBEAT = 2  # seconds
ACK_WITHIN = 6
WINDOW = 100  # revisions a returning worker may have missed
MOST_LINKS = 64
MOST_LEASES = 20  # workers of one call
GONE_AFTER = 6  # seconds without an acknowledgement after which an owner no longer keeps an older job out
CLOCK_STEP = 2000  # ms that a host's clock may jump back. Of two jobs that began closer together, the last to link wins
LARGEST = 256  # characters of one message from the worker
connect = psycopg.AsyncConnection.connect


class Link:
    """One connected worker. It keeps no queue: a slow worker gets the latest state."""

    def __init__(self, socket, call, lease):
        self.socket, self.call, self.lease = socket, call, lease
        self.woken = asyncio.Event()
        self.code = None  # why the link ends
        self.refresh = None  # the number of the worker's last request for a whole state
        self.noted = 0.0  # the acknowledgement that the table knows of
        self.sent = self.newest = (0, 0)  # (revision, epoch): last sent, last seen in the table
        self.heard = self.spoke = 0.0

    def end(self, code):
        self.code = self.code or code
        self.woken.set()

    async def listen(self):
        try:
            while True:
                text = await self.socket.receive_text()
                message = json.loads(text) if len(text) <= LARGEST else None
                kind = message.get("type") if isinstance(message, dict) else None
                revision = message.get("revision") if kind == "ack" else None
                if kind == "refresh" and type(message.get("id")) is int:
                    self.refresh = message["id"]
                    self.woken.set()
                elif type(revision) is not int or not 0 <= revision <= self.sent[0]:
                    return self.end(MALFORMED)
                self.heard = time.monotonic()
        except (ValueError, KeyError):  # not JSON, or not text
            self.end(MALFORMED)
        except (WebSocketDisconnect, RuntimeError):
            self.end(GONE)

    async def talk(self, facts, after):
        """`after` is the revision a returning worker already has, or 0."""
        state = None
        self.heard = time.monotonic()
        while self.code is None:
            if state is None or self.refresh is not None or self.newest[0] > self.sent[0]:
                request, self.refresh = self.refresh, None
                head, new = await asyncio.to_thread(_state, self.call, facts)
                known = after if state is None else self.sent[0]
                if request is not None or (state is None and not after):
                    message = {"type": "snapshot", "id": request or 0, "state": new}
                elif state is None:
                    message = {"type": "delta", "after": known, "state": {} if head[0] == known else new}
                else:
                    message = {"type": "delta", "after": known,
                               "state": {name: value for name, value in new.items() if value != state[name]}}
                state, self.sent = new, head
                await self.send(message)
            elif time.monotonic() - self.spoke >= HEARTBEAT / 2:
                await self.send({"type": "heartbeat"})
            await self.woken.wait()
            self.woken.clear()
            if time.monotonic() - self.heard > ACK_WITHIN:
                self.end(SILENT)

    async def send(self, message):
        text = json.dumps({**message, "revision": self.sent[0], "epoch": self.sent[1]})
        self.spoke = time.monotonic()
        try:
            await asyncio.wait_for(self.socket.send_text(text), ACK_WITHIN)
        except TimeoutError:
            self.end(SILENT)
        except (WebSocketDisconnect, RuntimeError):
            self.end(GONE)


class Hub:
    """Watches the table for all links of this process over one connection, which is open only while there are any."""

    def __init__(self):
        self.links = {}  # (call, lease) -> Link
        self.task = None
        self.open = 0  # links and links being made

    def add(self, link):
        previous = self.links.get((link.call, link.lease))
        if previous:
            previous.end(AGAIN)
        self.links[link.call, link.lease] = link
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._watch())

    def remove(self, link):
        if self.links.get((link.call, link.lease)) is link:
            del self.links[link.call, link.lease]

    async def _watch(self):
        while self.links:
            try:
                async with await connect(autocommit=True) as db:
                    await db.execute("LISTEN vocura_control")
                    while self.links:
                        await self._look(db)
                        async for _ in db.notifies(timeout=HEARTBEAT, stop_after=1):
                            pass
            except (psycopg.Error, OSError) as exc:  # no heartbeats meanwhile, so the workers go back to polling
                logging.warning("Control stream cannot read its table (%s)", type(exc).__name__)
                await asyncio.sleep(1)

    async def _look(self, db):
        links = list(self.links.values())
        if heard := [link for link in links if link.heard > link.noted]:
            for link in heard:
                link.noted = link.heard
            await db.execute(SEEN, ([link.call for link in heard], [link.lease for link in heard],
                                    [time.monotonic() - link.noted for link in heard]))
        heads = {row[0]: row[1:] for row in await (await db.execute(HEADS, ([link.call for link in links],))).fetchall()}
        for link in links:
            closed, lease, *newest = heads.get(link.call, (True, None, 0, 0))
            if closed:
                link.end(CLOSED)
            elif lease != link.lease:
                link.end(REPLACED)
            link.newest = tuple(newest)
            link.woken.set()


SEEN = """UPDATE control_outbox o SET seen=clock_timestamp()-make_interval(secs=>n.ago), heard=o.heard+1
    FROM unnest(%s::uuid[],%s::uuid[],%s::float8[]) n(call,lease,ago) WHERE o.call_id=n.call AND o.lease=n.lease"""
HEADS = """SELECT c.id, c.closed_at IS NOT NULL,
        (SELECT lease FROM control_outbox w WHERE w.call_id=c.id AND lease IS NOT NULL ORDER BY seq DESC LIMIT 1),
        count(o.call_id), count(o.call_id) FILTER (WHERE o.owner)
    FROM calls c LEFT JOIN control_outbox o ON o.call_id=c.id WHERE c.id=ANY(%s) GROUP BY c.id"""


def _head(db, call):
    return db.execute("SELECT count(*), count(*) FILTER (WHERE owner) FROM control_outbox WHERE call_id=%s",
                      (call,)).fetchone()


def _state(call, facts):
    """((revision, epoch), facts). The facts are never older than the revision."""
    with psycopg.connect(autocommit=True) as db:
        head = _head(db, call)
        for _ in range(3):
            before, now = head, facts(call)
            head = _head(db, call)
            if head == before:
                break
    return before, {name: now.get(name) for name in FACTS}


def _bind(call, lease, started, after, owner_heard=None):
    """Make this worker the owner of the call. -> (close code or None, revision it may continue from), or None: refused.
    (UNDECIDED, the owner's count of acknowledgements): an older job, and the owner has not shown that it is still there since
    that count was `owner_heard`. One more is no proof: it may have been heard before the question and written down after it.

    Both locks are taken in the order of the takeover routes, so no change can slip between binding and the first look."""
    with psycopg.connect() as db:
        db.execute("SET LOCAL lock_timeout='3s'")
        row = db.execute("SELECT closed_at IS NOT NULL FROM calls WHERE id=%s FOR UPDATE", (call,)).fetchone()
        if not row or row[0]:
            return row and (CLOSED, 0)
        db.execute("SELECT 1 FROM handoffs WHERE call_id=%s FOR UPDATE", (call,))
        owners = _owners(db, call)
        if _replaced(owners, lease, started):
            heard = owners[-1][2]
            known = any(lease == owner[0] for owner in owners)
            return (REPLACED, 0) if known or (owner_heard is not None and heard > owner_heard + 1) else (UNDECIDED, heard)
        if owners and lease == owners[-1][0]:
            revision = _head(db, call)[0]
            return None, after if 0 < after <= revision <= after + WINDOW else 0
        if len(owners) >= MOST_LEASES:
            return None
        db.execute("INSERT INTO control_outbox(call_id,source,owner,lease,started,seen) VALUES (%s,'worker',true,%s,%s,clock_timestamp())",
                   (call, lease, started))
        db.execute("SELECT pg_notify('vocura_control','')")
        return None, 0


def _owners(db, call):
    """[(lease, job start, count of acknowledgements, whether the last is recent)] of every worker that has owned this call, the present one last."""
    return db.execute("""SELECT lease, started, heard,
            coalesce(seen BETWEEN clock_timestamp()-make_interval(secs=>%s) AND clock_timestamp()+interval '2 seconds', false)
        FROM control_outbox WHERE call_id=%s AND lease IS NOT NULL ORDER BY seq""", (GONE_AFTER, call)).fetchall()


def _replaced(owners, lease, started):
    leases = [owner[0] for owner in owners]
    if lease in leases:
        return lease != leases[-1]
    # Clocks can be wrong, so an older job is kept out only by an owner that is still there.
    return bool(owners) and owners[-1][3] and started < owners[-1][1] - CLOCK_STEP


def epoch(db, call):
    """The ownership epoch of a call. 0 if no worker ever followed it."""
    return _head(db, call)[1]


def retired(call, lease, started):
    """Whether a newer worker owns the call, also if this one never linked."""
    if lease is None:
        return False
    with psycopg.connect() as db:
        return _replaced(_owners(db, call), lease, started)


def forget(db):
    """Rows of calls that ended long ago. A call lasts minutes, so the count of a live call never falls."""
    db.execute("DELETE FROM control_outbox WHERE at < now() - interval '1 day'")


def _asked(headers):
    """(lease, job start, after) of an authorised worker that speaks this version, or None."""
    token = os.environ["SERVICE_TOKEN"]
    if not PUSH or not compare_digest(headers.get("x-service-token", "").encode(), token.encode()):
        return None
    offered = [name.strip() for name in headers.get("sec-websocket-protocol", "").split(",")]
    after, started = headers.get("x-control-after", "0"), headers.get("x-worker-started", "")
    if PROTOCOL not in offered or not all(n.isascii() and n.isdigit() and len(n) < 15 for n in (after, started)):
        return None
    try:
        return UUID(headers.get("x-worker-lease", "")), int(started), int(after)
    except ValueError:
        return None


def mount(app, facts):
    """`facts(call)` returns what GET /internal/calls/{call}/transfer returns."""
    hub = Hub()

    @app.websocket(PATH)
    async def control(socket: WebSocket, call: UUID):
        asked = _asked(socket.headers)
        if not asked or hub.open >= MOST_LINKS:
            return await socket.close()  # before accept: HTTP 403
        hub.open += 1
        try:
            await _serve(hub, socket, call, facts, *asked)
        finally:
            hub.open -= 1


async def _serve(hub, socket, call, facts, lease, started, after):
    try:
        bound = await asyncio.to_thread(_bind, call, lease, started, after)
        heard, ends = bound and bound[1], time.monotonic() + GONE_AFTER + 1
        while bound and bound[0] == UNDECIDED:  # until the owner shows that it is there, or is known to be gone
            if time.monotonic() > ends:
                bound = None  # the worker polls, and asks again
                break
            await asyncio.sleep(0.5)
            bound = await asyncio.to_thread(_bind, call, lease, started, after, heard)
    except psycopg.Error as exc:
        logging.warning("Control link not bound (%s)", type(exc).__name__)
        bound = None
    if not bound:
        return await socket.close()
    code, after = bound
    await socket.accept(subprotocol=PROTOCOL)
    if code:
        return await socket.close(code)
    link = Link(socket, call, lease)
    hub.add(link)
    listening = asyncio.create_task(link.listen())
    try:
        await link.talk(facts, after)
    except Exception as exc:  # the type only: a message could quote what was read
        logging.warning("Control link failed (%s)", type(exc).__name__)
        link.end(FAILED)
    finally:
        hub.remove(link)
        listening.cancel()
    try:
        await asyncio.wait_for(socket.close(link.code), ACK_WITHIN)
    except (TimeoutError, RuntimeError, WebSocketDisconnect):
        pass
