"""Which Sarvam key to try first. Pure: no LiveKit, no network.

SARVAM_API_KEY is the main key; SARVAM_API_KEY_2 to SARVAM_API_KEY_5 are optional spares. When a key fails during a
call (most often HTTP 402, the account is out of credit), the call carries on with the next key, and the failed key
is moved to the back for later calls. The keys themselves are never written anywhere: the failure note stores
only a short hash of each key and the time it failed.
"""
import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:         # Windows: one developer at a time
    fcntl = None

KEY_NAMES = ("SARVAM_API_KEY", "SARVAM_API_KEY_2", "SARVAM_API_KEY_3", "SARVAM_API_KEY_4", "SARVAM_API_KEY_5")
NOTES = Path(os.environ.get("SARVAM_KEY_NOTES") or "/tmp/sarvam-key-failures.json")


class Key(str):
    """A key that does not show itself when printed, formatted or logged. Only encode() gives the real bytes. The older
    cloud path keeps plain strings, because the library it hands them to may call str()."""

    def __repr__(self):
        return f"<key {tag(self)}>"

    __str__ = __repr__

    def __format__(self, spec):
        return format(repr(self), spec)


def configured(env=os.environ, names=KEY_NAMES):
    keys = []
    for name in KEY_NAMES:
        key = (env.get(name) or "").strip() if name in names else ""
        if key and key not in keys:
            keys.append(key)
    return keys


def tag(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def failures(path=None):
    try:
        return json.loads(Path(path or NOTES).read_text())
    except (OSError, ValueError):
        return {}


def in_order(keys, path=None):
    """Keys that have not failed keep their order; failed ones go last, the longest-ago failure first."""
    seen = failures(path)
    return sorted(keys, key=lambda key: seen.get(tag(key), 0))


RESTED = 1800      # seconds: a key that failed this recently is tried only after everything else


def rested(keys, path=None, now=time.time):
    """The keys that have not failed lately, in order. All of them when every one has."""
    seen = failures(path)
    return [key for key in keys if now() - seen.get(tag(key), 0) > RESTED] or list(keys)


@contextmanager
def alone(path):
    """Every call has a process of its own, and calls that start together find the same empty keys together."""
    with open(path.with_name(path.name + ".lock"), "w") as held:
        if fcntl:
            fcntl.flock(held, fcntl.LOCK_EX)
        yield


def note(key, available, path=None, now=time.time):
    path = Path(path or NOTES)
    try:
        with alone(path):
            seen = failures(path)
            if available:
                seen.pop(tag(key), None)
            else:
                seen[tag(key)] = now()
            spare = path.with_name(path.name + ".new")
            spare.write_text(json.dumps(seen))
            os.replace(spare, path)
    except OSError:
        pass  # only an ordering hint: a call never fails because the note could not be written
