"""Offline noncommercial QA using the published AI4Bharat IndicVoices subset."""
import hashlib
import json
from pathlib import Path

from prepare_speech_checks import CACHE

SHARD = "train-00000-of-00040.parquet"
SHA = "86347057eab43311f85c1da5c2bf4d8f0e414a6ae40c93ec25d2e2ee0d214bdf"


def prepare():
    import pyarrow.parquet as pq
    output = CACHE / "indian-short"
    source = output / SHARD
    with source.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected public shard")
    pairs, speakers = [], set()
    for batch in pq.ParquetFile(source).iter_batches(batch_size=64):
        for row in batch.to_pylist():
            if row["source"] != "indicvoices_hi" or row["scenario"] != "Conversation":
                continue
            ref = row["text"].strip()
            if not 1 <= len(ref.split()) <= 3 or "<" in ref:
                continue
            speakers.add(row["speaker"])
            name = f"conversation-{len(pairs)}.flac"
            audio = row["audio"]["bytes"]
            (output/name).write_bytes(audio)
            pairs.append({"file": name, "reference": ref, "sha": hashlib.sha256(audio).hexdigest()})
    print(len(pairs), "clips", len(speakers), "speaker tags")
    (output/"pairs.json").write_text(json.dumps(pairs, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    prepare()
