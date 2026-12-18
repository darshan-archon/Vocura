"""Prepare a fixed, noncommercial speech benchmark. No code from the datasets runs.

Google FLEURS Hindi test (CC BY 4.0) and Soket Labs CoSHE via Trelis'
CoSHE-500 (CC BY-NC 4.0). See docs/SPEECH_EVALUATION.md for attribution.
Requires Python 3.11+ and pyarrow in an isolated environment.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import urllib.request


CACHE = Path(__file__).resolve().parents[1] / ".runtime" / "voices"
SOURCES = {
    "hi": ("google/fleurs", "70bb2e84b976b7e960aa89f1c648e09c59f894dd",
           "parquet-data/hi_in/test-00000-of-00001.parquet",
           "8a0be26c5584c1478233a6f47fb90275c713f72565327ea1da76c9f1cd5dd38b"),
    "mix": ("Trelis/CoSHE-500", "3da116bac98bfe5349f9b454d95a17a43483e1e8",
            "data/eval-00000-of-00001.parquet",
            "b5201501cde4134b2bcb70151f2b97aa0daf8b0c117b9e6c1dc494c4c230c926"),
}


def fetch(key):
    repo, rev, name, checksum = SOURCES[key]
    path = CACHE / (key + ".parquet")
    source = path if path.exists() else path.with_suffix(".part")
    if source != path:
        with urllib.request.urlopen(f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{name}", timeout=100) as stream:
            with source.open("wb") as out:
                shutil.copyfileobj(stream, out, length=1024*1024)
    with source.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != checksum:
            raise ValueError(f"Checksum mismatch for {key}")
    if path != source:
        source.replace(path)
    return path


def prepare(key):
    import pyarrow.parquet as pq
    file = pq.ParquetFile(fetch(key))
    # Select by reference only, independent of model output. De-duplicate text.
    refs = next(c for c in ("transcription", "raw_transcription") if c in file.schema_arrow.names)
    rows = file.read(columns=[refs]).column(0).to_pylist()
    order = list(range(len(rows)))
    random.Random(861).shuffle(order)
    selected, seen = [], set()
    for i in order:
        ref = rows[i].strip()
        if not ref or ref in seen:
            continue
        if key == "mix" and (len(re.findall("[A-Za-z]+", ref)) < 3
                             or len(re.findall(r"[\u0900-\u097f]+", ref)) < 3):
            continue
        selected.append(i)
        seen.add(ref)
        if len(selected) == 32:
            break
    assert len(selected) == 32
    root = CACHE / "sample"
    root.mkdir(exist_ok=True)
    pos = 0
    for batch in file.iter_batches(batch_size=16, columns=["audio"]):
        for ix in range(batch.num_rows):
            if pos in selected:
                data = batch.column(0)[ix].as_py()["bytes"]
                (root / f"{key}-{pos}.audio").write_bytes(data)
            pos += 1
    entries = [{"id": f"{key}-{i}", "reference": rows[i], "split": "dev" if n < 8 else "test"}
               for n, i in enumerate(selected)]
    (root / (key + ".json")).write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    print(f"{key}: {len(entries)} clip and reference pairs ready", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", choices=list(SOURCES), action="append")
    CACHE.mkdir(exist_ok=True, parents=True)
    for group in parser.parse_args().set or SOURCES:
        prepare(group)
