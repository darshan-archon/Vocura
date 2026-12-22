"""Copy the contract into both services. `--check` only reports differences and exits 1 if there are any."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVICES = HERE.parents[1] / "services"
TARGETS = (SERVICES / "api" / "reception", SERVICES / "voice" / "engine")
FILES = ("events.json", "events.py", "sequences.json", "fixtures.json")


def text(path):
    # Git may check the copies out with other line endings than the original.
    return path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else None


def main(check):
    different = [target / name for target in TARGETS for name in FILES if text(target / name) != text(HERE / name)]
    for path in different:
        print("differs:" if check else "updated:", path.relative_to(HERE.parents[1]).as_posix())
        if not check:
            path.write_bytes((HERE / path.name).read_bytes())
    return 1 if check and different else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
