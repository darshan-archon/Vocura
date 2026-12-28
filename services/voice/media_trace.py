"""Per-room media attribution. No text, credentials or audio in a receipt."""
from collections import deque
import hashlib
from pathlib import Path
import time

WORKER = hashlib.sha256(b"".join(
    hashlib.sha256(p.read_bytes()).digest() for p in sorted(Path(__file__).parent.glob("*.py"))
    if not p.name.startswith(("test_", "check_"))
)).hexdigest()[:16]


def key(text):
    return hashlib.sha256(text.strip().encode()).digest()


def ms(start):
    return round(1000*(time.monotonic()-start))


class MediaTrace:
    def __init__(self):
        self.segments = deque(maxlen=4)
        self.pending = {}
        self.began = self.ended = None

    def vad(self, speaking):
        if speaking:
            self.began, self.ended = time.monotonic(), None
        elif self.began and not self.ended:
            self.ended = time.monotonic()

    def segment(self, text, **fields):
        self.segments.append((key(text), time.monotonic(), fields))

    def begin(self, uid, text, metrics=None):
        """`metrics` is LiveKit's own measure of this turn, both from the moment the caller stopped speaking: until the
        last words were text, and until the turn was over."""
        fields = dict(worker=WORKER)
        for name, given in (("heard_ms", "transcription_delay"), ("turn_ms", "end_of_turn_delay")):
            if isinstance(value := (metrics or {}).get(given), (int, float)):
                fields[name] = round(1000*value)
        matches = [part for part in self.segments if part[0] == key(text) and ms(part[1]) < 10000]
        if len(matches) == 1:
            self.segments.remove(matches[0])
            fields.update(matches[0][2])
        if self.ended and self.began and ms(self.ended) < 10000:
            fields.update(vad_ms=round(1000*(self.ended-self.began)), endpoint_ms=ms(self.ended))
            self.began = self.ended = None
        if len(self.pending) >= 8:
            self.pending.pop(next(iter(self.pending)))
        self.pending[uid] = (time.monotonic(), fields, None)

    def answer(self, uid, text):
        if uid in self.pending:
            start, fields, _ = self.pending[uid]
            fields["send_ms"] = ms(start)
            self.pending[uid] = (start, fields, key(text))

    def first(self, text, elapsed):
        matching = [f for _, f, digest in self.pending.values() if digest == key(text)]
        if len(matching) == 1:
            matching[0].setdefault("first_pcm_ms", elapsed)

    def receipt(self, uid, phase):
        if uid not in self.pending:
            return {}
        start, fields, _ = self.pending[uid]
        if phase == "started":
            fields["playout_ms"] = ms(start)
        else:
            del self.pending[uid]
        return {k:v for k,v in fields.items() if isinstance(v,str) or 0 <= v <= 120000}
