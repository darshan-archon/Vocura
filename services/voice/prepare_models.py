"""Download the pinned local speech models once, on purpose. Runtime inference then works offline.

    python prepare_models.py --output <dir>      (or set SPEECH_MODELS)

Nothing is downloaded unless you run this. The Hindi Piper voice (pratham) is licensed for noncommercial use; read its MODEL_CARD.
"""
import argparse
import hashlib
import os
import shutil
import sys
import urllib.request
from pathlib import Path

WHISPER = 'https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120'
PIPER = 'https://huggingface.co/rhasspy/piper-voices/resolve/3aa81dc90fa03bbac332095ba85e1f705d495d13'
WHISPER_FILES = ('config.json', 'tokenizer.json', 'vocabulary.txt', 'model.bin')
WHISPER_SHA256 = {'model.bin': '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671'}
VOICES = [
    ('en/en_US/lessac/medium', 'en_US-lessac-medium', '5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f'),
    ('hi/hi_IN/pratham/medium', 'hi_IN-pratham-medium', '169964b0871667f6793416d4b35e97357a68ba1ad01df8580c28048989ee7693'),
]


INDIC_URL = ("https://huggingface.co/daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8/"
             "resolve/a8ffc1367991f55519533c4f83f5bc383a7a35a4")
INDIC_SHA256 = {
    "tokens.txt": "152e58dc9469feb8f74fb006245616ad7cd91b3f7a5ace72ec53f970db10c981",
    "LICENSE": "b6495c84ae27fe11a8578f4bb1145752809d6155ef34090c78fce73132259ee9",
    "model.int8.onnx": "00da0b531b40ca5e85047d228be4737d3d2b2a7c3b02cb47b43c74a512a7db3e",
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch(url, destination, checksum=None):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if checksum and destination.exists() and digest(destination) == checksum:
        return
    temporary = destination.with_suffix(destination.suffix + '.part')
    with urllib.request.urlopen(url, timeout=120) as response, temporary.open('wb') as out:
        shutil.copyfileobj(response, out)
    if checksum and digest(temporary) != checksum:
        temporary.unlink()
        raise ValueError(f'Checksum failed for {destination.name}')
    temporary.replace(destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', default=os.getenv('SPEECH_MODELS'), help='target directory (default: $SPEECH_MODELS)')
    parser.add_argument('--with-events', action='store_true', help='also prepare the optional audio event model')
    parser.add_argument('--with-indic', action='store_true', help='prepare the CPU Hindi and Hinglish recognizer')
    parser.add_argument('--with-hinglish', action='store_true', help='also fetch the optional bilingual decoder and Indic fallback')
    args = parser.parse_args(argv)
    if not args.output:
        parser.error('give --output <dir> or set SPEECH_MODELS (no default, so nothing lands on the wrong drive)')
    root = Path(args.output)
    if args.with_hinglish:
        from hinglish import CHECKSUMS, URL
        for name, checksum in CHECKSUMS.items():
            fetch(f"{URL}/{name}", root / "hinglish-v2" / name, checksum)
    if args.with_indic or args.with_hinglish:
        for name, checksum in INDIC_SHA256.items():
            fetch(f"{INDIC_URL}/{name}", root / "indic-hi" / name, checksum)
    if args.with_events:
        from acoustics import MODEL_URL, MODEL_SHA
        fetch(MODEL_URL, root / 'yamnet.tflite', MODEL_SHA)
    for name in WHISPER_FILES:
        fetch(f'{WHISPER}/{name}', root / 'whisper-small' / name, WHISPER_SHA256.get(name))
    for folder, name, checksum in VOICES:
        for ext in ('.onnx', '.onnx.json'):
            fetch(f'{PIPER}/{folder}/{name}{ext}', root / (name + ext), checksum if ext == '.onnx' else None)
        fetch(f'{PIPER}/{folder}/MODEL_CARD', root / (name + '-MODEL_CARD.txt'))
    print(f'Local speech models ready in {root}')


if __name__ == '__main__':
    sys.exit(main())
