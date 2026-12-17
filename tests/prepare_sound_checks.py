"""Download the non-commercial ESC-50 research subset to the ignored test cache.
Attribution, licenses and sampling method are in docs/OFFLINE_CHECKS.md.
"""
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import urllib.request
import wave

BASE = "https://raw.githubusercontent.com/karolpiczak/ESC-50/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/"
INDEX_HASH = "ca660da60191a97de289983a05821c9382d852a38a2ba8428980816b68cf6246"
CACHE = Path(__file__).resolve().parents[1] / ".runtime" / "esc"
GROUPS = ("coughing", "crying_baby", "breathing", "sneezing", "keyboard_typing", "rain", "door_wood_knock", "laughing")


def fetch(name):
    path = CACHE / name
    if not path.exists():
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(BASE + "audio/" + name, tmp)
        with wave.open(str(tmp)) as wav:
            if wav.getnframes() != 220500 or wav.getnchannels() != 1:
                raise ValueError(name)
        tmp.replace(path)


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True, parents=True)
    with urllib.request.urlopen(BASE+"meta/esc50.csv",timeout=30) as stream:
        index = stream.read()
    if hashlib.sha256(index).hexdigest() != INDEX_HASH:
        raise SystemExit("Unexpected ESC-50 index")
    rows = list(csv.DictReader(index.decode().splitlines()))
    names = [r["filename"] for group in GROUPS
             for r in [row for row in rows if row["category"] == group][:(40 if group=="coughing" else 12)]]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, names))
    print(len(names), "ESC-50 test clips ready")
