"""Opt-in, local audio-event hints for communication recovery. No medical inference.

No waveform, embedding or score leaves the worker. Consume only the authenticated
caller microphone, in bounded overlapping windows. Never classify room mixes.
"""
import asyncio
from collections import deque
from hashlib import sha256
import logging
import math
from statistics import median
from time import monotonic
import zipfile


MODEL_URL = "https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite"
MODEL_SHA = "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf"
WINDOW = 15600  # 16 kHz mono samples for this pinned LiteRT export
HOP = 7680
LOG = logging.getLogger(__name__)


class Classifier:
    def __init__(self, path):
        from ai_edge_litert.interpreter import Interpreter
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != MODEL_SHA:
            raise ValueError("Audio event model checksum mismatch")
        with zipfile.ZipFile(path) as archive:
            self.labels = archive.read("yamnet_label_list.txt").decode().splitlines()
        self.model = Interpreter(model_content=raw, num_threads=1)
        self.model.allocate_tensors()
        self.input = self.model.get_input_details()[0]["index"]
        self.output = self.model.get_output_details()[0]["index"]

    def measure(self, pcm):
        import numpy as np
        signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        db = 10 * math.log10(max(1e-12, float(signal @ signal) / len(signal)))
        if db < -58 or np.mean(np.abs(signal) > .99) > .08:
            return {}, db  # silence or severe overload
        self.model.set_tensor(self.input, signal)
        self.model.invoke()
        return dict(zip(self.labels, self.model.get_tensor(self.output)[0])), db


# Heuristic operating points for the demo, not calibrated probabilities.
LIMITS = {"Cough": .32, "Gasp": .32, "Wheeze": .32, "Pant": .45,
          "Crying, sobbing": .48, "Screaming": .55, "Wail, moan": .5}


class Pattern:
    def __init__(self):
        self.levels = deque(maxlen=32)
        self.hits = deque(maxlen=6)
        self.faint = deque(maxlen=6)
        self.heard = deque(maxlen=60)       # every level of speech, in order
        self.last = -100.

    def reset(self):
        self.hits.clear()
        self.faint.clear()

    def others(self, db):
        """Speech at this level was there before, and the caller then spoke well above it: other people in the room, not a
        caller fading away. A crowd was answered with "Can you hear me?" and its callers were sent to staff."""
        levels = list(self.heard)
        louder = max((i for i, x in enumerate(levels) if x >= db+10), default=0)
        return sum(abs(x-db) < 5 for x in levels[:louder]) >= 3

    def sample(self, scores, db, now):
        for events in (self.hits, self.faint):
            while events and now-events[0] > 14:
                events.popleft()
        speech = scores.get("Speech", 0) >= .5
        blocked = max((scores.get(label, 0) for label in
                      ("Music", "Laughter", "Baby cry, infant cry", "Sneeze", "Snoring")), default=0) > .45
        if blocked or now-self.last < 20:
            return None
        if any(scores.get(label, 0) >= limit for label, limit in LIMITS.items()):
            if not self.hits or now-self.hits[-1] >= 1.6:
                self.hits.append(now)
        elif speech:
            soft = len(self.levels) >= 8 and db < median(self.levels)-14
            others = soft and self.others(db)
            self.heard.append(db)
            if others:
                pass
            elif soft:
                self.faint.append(now)
            else:
                self.levels.append(db)
                self.faint.clear()
        # A stable soft voice, a single sound, silence or pitch alone never qualifies.
        cue = ("repeated_sound" if len(self.hits) >= 2 else
               "fading_speech" if len(self.faint) >= 5 else None)
        if cue:
            self.last = now
            self.reset()
        return cue


class Monitor:
    """Attach one bounded reader to the caller track. Replace it on republish."""
    def __init__(self, classifier, allowed, check):
        self.classifier = classifier
        self.allowed = allowed
        self.check = check
        self.reader = None
        self.track = None
        self.tasks = set()
        self.lock = asyncio.Lock()

    def attach(self, track, publication, participant):
        from livekit import rtc
        if (participant.identity != self.caller or publication.source != rtc.TrackSource.SOURCE_MICROPHONE
                or track.kind != rtc.TrackKind.KIND_AUDIO or track is self.track):
            return
        if self.reader:
            self.reader.cancel()
        self.track = track
        self.reader = asyncio.create_task(self.read(track, publication))
        self.tasks.add(self.reader)
        self.reader.add_done_callback(self.tasks.discard)

    def start(self, room, patient):
        self.room, self.caller = room, patient.identity
        room.on("track_subscribed", self.attach)
        for publication in patient.track_publications.values():
            if publication.track:
                self.attach(publication.track, publication, patient)

    async def close(self):
        self.room.off("track_subscribed", self.attach)
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def read(self, track, publication):
        from livekit import rtc
        stream = rtc.AudioStream(track, sample_rate=16000, num_channels=1,
                                 frame_size_ms=40, capacity=28)
        policy = Pattern()
        buffer = bytearray()
        last = monotonic()
        try:
            async for event in stream:
                now = monotonic()
                if now-last > .65 or publication.muted or not self.allowed():
                    buffer.clear()
                    policy.reset()
                last = now
                if publication.muted or not self.allowed():
                    continue
                buffer.extend(event.frame.data.cast("B"))
                if len(buffer) < 2 * WINDOW:
                    continue
                pcm = bytes(buffer[:2*WINDOW])
                del buffer[:2*HOP]
                async with self.lock:
                    scores, db = await asyncio.to_thread(self.classifier.measure, pcm)
                cue = policy.sample(scores, db, now)
                if cue and not publication.muted and self.allowed():
                    await self.check(cue, publication)
        except Exception:
            LOG.exception("Audio checks stopped. Normal speech and manual assistance remain available.")
        finally:
            await stream.aclose()
