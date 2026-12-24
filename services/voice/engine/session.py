"""The per-call owner: ownership epoch, generation, mute, readiness, and the one guard on everything spoken."""
from engine.interruption import Interruption
from engine.playback import Playback


class Session:
    def __init__(self, call_id, synthesize, sink, send, **options):
        self.playback = Playback(call_id, synthesize, sink, send, **options)
        self.interruption = Interruption(self.playback)
        self.epoch = 0
        self.generation = 0  # rises whenever speech prepared earlier may be obsolete
        self.muted = self.closed = False
        self._warm = self._media = self._snapshot = False

    @property
    def ready(self):
        return self._connected and self._snapshot

    @property
    def _connected(self):
        return self._warm and self._media and not self.closed

    def model_warm(self):
        self._warm = True

    def media_registered(self):
        self._media = True

    def snapshot(self, epoch, muted=False):
        """The control state from the API. False if it is older than what is already known."""
        if self.closed or epoch < self.epoch:
            return False
        if self._snapshot and epoch > self.epoch:
            self.owner_changed(epoch)
        self.epoch, self._snapshot = epoch, True
        if muted:
            self.mute()
        else:
            self.unmute()
        return True

    def owner_changed(self, epoch):
        if epoch > self.epoch:
            self._stop()  # receipts keep the epoch the speech was played under
            self.epoch, self._snapshot = epoch, False
            self.muted = True  # until the snapshot says who owns the call now

    def media_lost(self):
        """The connection dropped or the caller left. What was heard is unknown, and nothing resumes by itself."""
        self._stop("unknown")
        self._media = self._snapshot = False

    def mute(self):
        if not self.muted:
            self.muted = True
            self._stop()

    def unmute(self):
        self.muted = False

    def say(self, response_id, text, *, turn_id=None, protected=False, tracked=True, notice=False,
            lasting=False, unconfirmed=False, epoch=None, generation=None):
        """Every playable response comes through here. `generation` is the value read before the reply was
        prepared; pass it only for replies that must be withheld if the caller has spoken since. A `notice` is
        about the staff connection itself: the only speech allowed while muted. `unconfirmed` speech does not wait
        for the control state, only for the connection."""
        stale = not protected and generation is not None and generation != self.generation
        ready = self.ready or (unconfirmed and self._connected)
        if (self.muted and not notice) or not ready or stale or (epoch is not None and epoch != self.epoch):
            if tracked:
                self.playback.reply = False
            return None
        return self.playback.say(response_id, text, turn_id=turn_id, protected=protected, tracked=tracked,
                                 lasting=lasting or notice, epoch=self.epoch, generation=self.generation)

    def speech(self, utterance_id):
        if self.muted or self.closed:
            return
        self.generation += self.interruption.speech(utterance_id)

    def final(self, utterance_id, text):
        if self.muted or self.closed:
            return None
        turn = self.interruption.final(utterance_id, text)
        if turn:
            self.generation += 1
        return turn

    async def close(self):
        if not self.closed:
            self.closed = True
            self.generation += 1
        await self.playback.close()

    def _stop(self, kind="interrupted"):
        self.generation += 1
        self.playback.stop(hard=True, kind=kind)
