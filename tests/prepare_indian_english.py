"""Download only the four Hindi L1 readers from L2-ARCTIC v5 for noncommercial evaluation."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import shutil
import urllib.request

from prepare_speech_checks import CACHE

REVISION = "cc02fd37197966e5de11ad737f7affd577c61992"
BASE = f"https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0/resolve/{REVISION}"
SPEAKERS = {
    "ASI": "302dc53af870acb8378c2c8205062fb7af1b3ad8ebc61826f87faf7d3dc4e8ff",
    "RRBI": "9660858d6100fcb30c34f2230f8044a26d9942693a4334f0b32908f312eaf2ab",
    "SVBI": "b9741aaa999ed89e5c555470fcee8e2c12844f6ac03be1cd985bb786822e5126",
    "TNI": "35ad7e15cbcb70ef1eee020bde74b4b39c73890f45f7dba6ad76bb41cb5dc1c1",
}


def verified(speaker, download=False):
    path = CACHE / f"{speaker}.zip"
    source = path
    if not path.exists() and download:
        source = path.with_suffix(".part")
        with urllib.request.urlopen(f"{BASE}/{speaker}.zip", timeout=120) as response:
            with source.open("wb") as output:
                shutil.copyfileobj(response, output, 1024 * 1024)
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SPEAKERS[speaker]:
            raise ValueError(f"Invalid archive for {speaker}")
    if source != path:
        source.replace(path)
    return path


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        for path in pool.map(lambda name: verified(name, download=True), SPEAKERS):
            print(path.name, "verified", flush=True)
