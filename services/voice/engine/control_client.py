"""The worker's end of the control link: the API says at once who may speak (docs/v2s/M7-DESIGN.md).

While `connected` is false the worker polls as before. Losing the link never unmutes or resumes anything.
"""
import asyncio
import json
import logging
import random
from uuid import uuid4

PROTOCOL = "vocura.control.2"
CLOSED, REPLACED = 4000, 4001  # the call ended; a newer worker owns the call
SILENCE = 5  # seconds. The API sends something at least every 2
CONNECT = 10  # the API may take 7 to find out whether an earlier worker is still there
FIRST_WAIT, LONGEST_WAIT = 0.5, 15.0
LARGEST = 4096  # characters of one message


class Ended(Exception):
    """The API closed the link."""

    def __init__(self, code):
        super().__init__(f"closed ({code})")
        self.code = code


class Control:
    """`apply(facts, epoch, revision)` receives every change, `lost()` the loss of a working link, and `replaced()` that
    this worker no longer owns the call and must stay silent for good. All three are plain functions."""

    def __init__(self, dial, apply, lost, replaced, *, started=0, pause=asyncio.sleep, jitter=lambda: random.uniform(0.5, 1)):
        self.dial, self.apply, self.lost, self.replaced = dial, apply, lost, replaced
        self.pause, self.jitter = pause, jitter
        self.identity = {"X-Worker-Lease": str(uuid4()), "X-Worker-Started": str(started)}  # goes with every request
        self.revision = self.epoch = 0
        self.facts = {}
        self.connected = False
        self._wanted = 0  # the number of the request that a whole state must answer to be new enough
        self._worked = False  # this link has brought a state, or confirmed the last one

    async def run(self):
        wait = FIRST_WAIT
        while True:
            link, code, self._worked, self._wanted = None, None, False, 0
            try:
                link = await asyncio.wait_for(self.dial(self.identity, self.revision), CONNECT)
                while True:
                    await self._take(link, await asyncio.wait_for(link.receive(), SILENCE))
            except Exception as exc:  # the type only: a message could quote what was sent
                code = getattr(exc, "code", None)
                logging.info("Control link down (%s%s)", type(exc).__name__, f" {code}" if code else "")
            finally:
                self.connected = False
                if link:
                    await link.close()
            if code == REPLACED:
                self.replaced()
                return
            if self._worked:
                self.lost()
                wait = FIRST_WAIT
            if code == CLOSED:
                return
            await self.pause(wait * self.jitter())
            wait = min(wait * 2, LONGEST_WAIT)

    def polled(self, answer):
        """A poll that says something else is newer than what was pushed. Take nothing more from this link until it has sent a
        whole state that was asked for after the poll: a message already on its way may be older."""
        if not self.connected or any(answer.get(name) != value for name, value in self.facts.items()):
            self.facts, self.connected = {}, False
            self._wanted += 1

    async def _take(self, link, text):
        message = json.loads(text) if len(text) <= LARGEST else None
        if not isinstance(message, dict):
            raise ValueError("control message")
        kind, revision, epoch = message.get("type"), message.get("revision"), message.get("epoch")
        if kind not in ("snapshot", "delta", "heartbeat") or not _count(revision) or not _count(epoch):
            raise ValueError("control message")
        if epoch < self.epoch or revision < self.revision:
            return
        if kind == "snapshot" and message.get("id", 0) >= self._wanted:
            facts = message.get("state")
        elif self.facts and message.get("after", revision) == self.revision:
            facts = {**self.facts, **message.get("state", {})}
        elif self.facts and kind == "delta" and revision == self.revision:
            return  # delivered twice
        else:
            self.connected = False  # something is missing: the poll takes over until the snapshot arrives
            return await link.send(json.dumps({"type": "refresh", "id": self._wanted}))
        if kind != "heartbeat":
            if not isinstance(facts, dict) or not facts:
                raise ValueError("control state")
            self.apply(facts, epoch, revision)
            self.facts, self.epoch, self.revision = facts, epoch, revision
            self.connected = self._worked = True
        await link.send(json.dumps({"type": "ack", "revision": self.revision}))


def _count(value):
    return type(value) is int and value >= 0


def dialer(base, call, token):
    """dial(identity, after) over aiohttp, which the voice image has through livekit-agents."""
    import aiohttp

    class Link:
        def __init__(self, session, socket):
            self.session, self.socket = session, socket

        async def receive(self):
            message = await self.socket.receive()
            if message.type is not aiohttp.WSMsgType.TEXT:
                raise Ended(self.socket.close_code)
            return message.data

        async def send(self, text):
            await self.socket.send_str(text)

        async def close(self):
            await self.session.close()

    async def dial(identity, after):
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=CONNECT))
        try:
            socket = await session.ws_connect(
                f"{base}/internal/v2/calls/{call}/control", protocols=[PROTOCOL], max_msg_size=LARGEST * 4,
                timeout=aiohttp.ClientWSTimeout(ws_close=1),
                headers={**identity, "X-Service-Token": token, "X-Control-After": str(after)})
            if socket.protocol != PROTOCOL:
                await socket.close()
                raise ValueError("control version")
        except BaseException:
            await session.close()
            raise
        return Link(session, socket)
    return dial
