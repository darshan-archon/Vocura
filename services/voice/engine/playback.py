"""Phrase-by-phrase playback of approved text, with a stop latch and one receipt per response.

Injected: `synthesize(phrase) -> audio` (async), a sink with `async play(audio, protected) -> bool` (True only once
the phrase has finished playing) and `flush()` (drops buffered audio at once), and `async send(event)`.
"""
import asyncio
import logging
import re
import unicodedata
from collections import deque

from engine import events

BOUNDARY = re.compile(r"""[।॥]+["'”’)\]]*|[.!?…]+["'”’)\]]*(?=\s|$)|\n""")
ABBREVIATIONS = frozenset("dr mr mrs ms smt prof sr jr st rs vs e.g i.e a.m p.m approx ext tel "
                          "डॉ श्री श्रीमती रु क्र एम एस एन एल आर एफ एच आई डब्ल्यू एक्स वाई जेड".split())
VERBS = frozenset("है हैं हूँ था थी थे थीं हो दें लें लो दो गा गी गे".split())  # one syllable, but they end sentences


def _letter(part):
    """One letter, or one Devanagari syllable: how initials are written."""
    return (sum(unicodedata.category(char)[0] == "L" for char in part) == 1
            and all(unicodedata.category(char)[0] in "LM" for char in part))


def _continues(phrase, rest):
    """A full stop that belongs to a short form, an initial or a number, not to the end of a sentence."""
    if not phrase.endswith("."):
        return False
    words = phrase[:-1].split()
    word = words[-1].lstrip("(\"'“‘") if words else ""
    after = rest.lstrip()
    initial = _letter(word) and word != "I" and word not in VERBS and (word.isupper() or "ऀ" <= word[0] <= "ॿ")
    dotted = "." in word and all(_letter(part) or part in ABBREVIATIONS for part in word.split("."))
    return (word.lower() in ABBREVIATIONS or initial or dotted
            or (word.lower() == "no" and re.match(r"\S*\d", after) is not None)
            or (word[-1:].isdigit() and after[:1].isdigit())
            or (len(words) == 1 and word.isdigit() and len(word) <= 2))


def phrases(text):
    found, start = [], 0
    for match in BOUNDARY.finditer(text):
        phrase = text[start:match.end()].strip()
        if _continues(phrase, text[match.end():]):
            continue
        found.append(phrase)
        start = match.end()
    found.append(text[start:].strip())
    return [phrase for phrase in found if any(char.isalnum() for char in phrase)]


class Response:
    def __init__(self, response_id, text, parts, turn_id, protected, lasting, epoch, generation):
        self.id, self.text, self.phrases, self.turn_id = response_id, text, parts, turn_id
        self.protected, self.lasting, self.epoch, self.generation = protected, lasting, epoch, generation
        self.status = None  # then completed, interrupted or unknown, once
        self.started = False
        self.last_completed = None  # index of the last phrase the sink confirmed
        self.task = None
        self.played = []  # the sink's own record, one entry per phrase it began
        self._done = asyncio.Event()

    async def wait(self):
        await self._done.wait()
        return self.status


class Playback:
    def __init__(self, call_id, synthesize, sink, send, *, clock=None, limit=4, grace=1.0, whole=False):
        self.call_id, self.synthesize, self.sink, self.send = call_id, synthesize, sink, send
        self.clock = clock or (lambda: None)  # None: events.stamp reads the current time
        self.limit, self.grace = limit, grace
        self.whole = whole  # play each response as a single phrase
        self.queue = deque()
        self.current = None
        self.reply = None  # the latest reply the caller should have heard: a Response, or False if it was withheld
        self.seen = set()  # an id is accepted once, so a stopped response can never be reopened
        self.closed = False
        self.seq = 0
        self.outbox = deque()
        self.sender = None

    @property
    def heard(self):
        return self.reply is None or (self.reply is not False and self.reply.status == "completed")

    @property
    def busy(self):
        return bool(self.queue) or (self.current is not None and self.current.status is None)

    def say(self, response_id, text, *, turn_id=None, protected=False, tracked=True, lasting=False, epoch=0,
            generation=0):
        """Queue approved text. Returns the Response, or None if it will not be played. `tracked` is False for
        fillers and prompts, which say nothing about whether the caller heard the reply. `lasting` (a receipt, a notice
        about staff) still waits its turn when the caller speaks."""
        parts = phrases(text)
        if self.whole and parts:
            parts = [text.strip()]
        if self.closed or response_id in self.seen or not parts:
            return None
        # Protected (urgent) wording is never refused for lack of room.
        if not protected and sum(not item.protected for item in self.queue) >= self.limit:
            logging.warning("Playback queue full; response refused")
            if tracked:
                self.reply = False
            return None
        response = Response(response_id, text, parts, turn_id, protected, lasting, epoch, generation)
        self._event(response, "started")  # raises on a bad identifier before anything is queued
        self.seen.add(response_id)
        if protected:
            self.stop()  # ordinary speech gives way to an urgent message
        if tracked:
            self.reply = response
        # Urgent speech waits only for urgent speech.
        self.queue.insert(sum(item.protected for item in self.queue) if protected else len(self.queue), response)
        self._next()
        return response

    def stop(self, *, hard=False, cut=False, kind="interrupted"):
        """Latch first, then cancel and flush. `hard` (takeover, new owner, hangup) also stops protected speech and
        waiting lasting ones. `cut`: the sink itself was cut off, so the current response has ended even if protected."""
        current = self.current if self.current and not self.current.status else None
        keep = current is not None and current.protected and not (hard or cut)
        victims = [current] if current and not keep else []
        victims += [item for item in self.queue if hard or not (item.protected or item.lasting)]
        self.queue = deque(item for item in self.queue if item not in victims)
        for item in victims:
            self._finish(item, kind)
        if current in victims:
            current.task.cancel()
        if hard or (victims and not keep):
            try:
                self.sink.flush()
            except Exception as exc:
                logging.warning("Playback flush failed (%s)", type(exc).__name__)

    async def close(self):
        self.closed = True
        self.stop(hard=True)
        # Bounded: a sink or sender that swallows cancellation must not keep the call open.
        if self.current:
            _, stuck = await asyncio.wait({self.current.task}, timeout=max(self.grace, 0.1))
            if stuck:
                logging.warning("Playback sink ignored cancellation")
        if self.sender and not self.sender.done():
            _, late = await asyncio.wait({self.sender}, timeout=self.grace)
            for task in late:
                task.cancel()
                await asyncio.wait({task}, timeout=max(self.grace, 0.1))

    def _next(self):
        if self.current is None and self.queue and not self.closed:
            self.current = self.queue.popleft()
            self.current.task = asyncio.create_task(self._play(self.current))
            self.current.task.add_done_callback(self._ended)

    def _ended(self, task):
        self.current = None
        self._next()

    async def _play(self, response):
        ahead = None
        try:
            ahead = asyncio.create_task(self.synthesize(response.phrases[0]))
            for index in range(len(response.phrases)):
                audio = await ahead
                rest = response.phrases[index + 1:index + 2]
                ahead = asyncio.create_task(self.synthesize(rest[0])) if rest else None
                if response.status:
                    return
                if not response.started:
                    response.started = True
                    self._emit(response, "started")
                if not await self.sink.play(audio, response.protected):
                    return self._finish(response, "unknown")
                if response.status:
                    return
                response.last_completed = index
            self._finish(response, "completed")
        except asyncio.CancelledError:
            self._finish(response, "unknown")  # no effect after a stop, which has already latched
            raise
        except Exception as exc:
            logging.warning("Playback failed (%s)", type(exc).__name__)
            self._finish(response, "unknown")
        finally:
            if ahead:
                ahead.cancel()
                await asyncio.gather(ahead, return_exceptions=True)

    def _finish(self, response, status):
        if response.status:
            return
        response.status = status
        self._emit(response, status)
        response._done.set()

    def _event(self, response, kind):
        payload = {"response_id": response.id}
        if kind == "interrupted":
            payload["last_completed_phrase"] = response.last_completed
        return events.make("playback." + kind, self.call_id, "voice", turn_id=response.turn_id,
                           owner_epoch=response.epoch, generation=response.generation, seq=self.seq,
                           at=events.stamp(self.clock()), **payload)

    def _emit(self, response, kind):
        self.seq += 1
        self.outbox.append(self._event(response, kind))
        # Sent in order, off the playback path: a slow API never delays a stop.
        if self.sender is None or self.sender.done():
            self.sender = asyncio.create_task(self._send())

    async def _send(self):
        while self.outbox:
            try:
                await self.send(self.outbox.popleft())
            except Exception as exc:
                logging.warning("Playback receipt not sent (%s)", type(exc).__name__)
