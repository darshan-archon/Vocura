"""Prepare a fixed extra set of mixed-script references without scoring them."""
import json
import random
import re

import pyarrow.parquet as pq

from prepare_speech_checks import CACHE, fetch


def prepare():
    corpus = pq.ParquetFile(fetch("mix"))
    column = next(name for name in ("transcription", "raw_transcription")
                  if name in corpus.schema_arrow.names)
    texts = corpus.read(columns=[column]).column(0).to_pylist()
    baseline = json.loads((CACHE / "sample/mix.json").read_text(encoding="utf8"))
    seen = {row["reference"].strip() for row in baseline}
    indices = list(range(len(texts)))
    random.Random(11618).shuffle(indices)
    rows = {}
    for index in indices:
        ref = (texts[index] or "").strip()
        if (not ref or ref in seen or len(re.findall("[A-Za-z]+", ref)) < 3
                or len(re.findall("[\u0900-\u097f]+", ref)) < 3):
            continue
        rows[index] = ref
        seen.add(ref)
        if len(rows) == 16:
            break
    if len(rows) != 16:
        raise ValueError("Insufficient distinct mixed references")

    root = CACHE / "unseen-mix-148"
    root.mkdir(exist_ok=True)
    position = 0
    for batch in corpus.iter_batches(batch_size=16, columns=["audio"]):
        for item in batch.column(0).to_pylist():
            if position in rows:
                (root / f"mix-{position}.audio").write_bytes(item["bytes"])
            position += 1
        if position > max(rows):
            break
    manifest = [dict(id=f"mix-{i}", reference=ref, split="test")
                for i, ref in rows.items()]
    (root / "mix.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf8")
    print("New clips", len(rows))


if __name__ == "__main__":
    prepare()
