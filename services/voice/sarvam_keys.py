"""Which Sarvam key to try first. Pure: no LiveKit, no network.

SARVAM_API_KEY is the main key; SARVAM_API_KEY_2 and SARVAM_API_KEY_3 are optional spares. When a key fails during a
call (most often HTTP 402, the account is out of credit), the call carries on with the next key, and the failed key
is moved to the back for later calls. The keys themselves are never written anywhere: the failure note stores
only a short hash of each key and the time it failed.
"""
import hashlib
import json
import os
import time
from pathlib import Path

KEY_NAMES = ("SARVAM_API_KEY", "SARVAM_API_KEY_2", "SARVAM_API_KEY_3")
NOTES = Path(os.environ.get("SARVAM_KEY_NOTES") or "/tmp/sarvam-key-failures.json")


def configured(env=os.environ):
    keys = []
    for name in KEY_NAMES:
        key = (env.get(name) or "").strip()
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


def note(key, available, path=None, now=time.time):
    path = Path(path or NOTES)
    seen = failures(path)
    if available:
        seen.pop(tag(key), None)
    else:
        seen[tag(key)] = now()
    spare = path.with_name(path.name + ".new")
    try:
        spare.write_text(json.dumps(seen))
        os.replace(spare, path)
    except OSError:
        pass  # only an ordering hint: a call never fails because the note could not be written
