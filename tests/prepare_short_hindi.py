"""Prepare public read Hindi clips with at most three words for local evaluation."""
import csv
import hashlib
from io import StringIO
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from prepare_speech_checks import CACHE

REV = "46992089b3da520258998070658f72e43c4d8be6"
URL = f"https://huggingface.co/datasets/dhruvkys/hi-asr-1k/resolve/{REV}/test/"
SHA = "c957321dfda40542d7668882e0668cb4ac50dce22f468b77c6617b59838c7b98"


def prepare():
    output = CACHE / "short-hi"
    output.mkdir(exist_ok=True)
    with urllib.request.urlopen(URL + "metadata.csv", timeout=30) as stream:
        data = stream.read()
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Unexpected test metadata")
    rows = list(csv.DictReader(StringIO(data.decode("utf8")), delimiter="\t"))
    selected = [r for r in rows if 0 < len(r["text"].split()) <= 3]

    def fetch(row):
        name = row["file_name"].strip()
        if not re.fullmatch(r"(?:clips/)?common_voice_hi_\d+\.mp3", name):
            raise ValueError("Unexpected public clip path")
        path = output / name.split("/")[-1]
        if not path.exists():
            with urllib.request.urlopen(URL + "clips/" + path.name, timeout=35) as stream:
                pcm = stream.read()
            path.write_bytes(pcm)
        return {"file": path.name, "reference": row["text"], "sha": hashlib.sha256(path.read_bytes()).hexdigest()}

    with ThreadPoolExecutor(4) as workers:
        pairs = list(workers.map(fetch, selected))
    signature = hashlib.sha256("".join(r["sha"] for r in pairs).encode()).hexdigest()
    if signature != "a0cd05c31b0e68ddee5b4272da4c43447b622265e761fb9b5fa34fa5609abbb9":
        raise ValueError("Unexpected audio set")
    print(len(pairs), "clips verified")
    (output / "pairs.json").write_text(json.dumps(pairs, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    prepare()
