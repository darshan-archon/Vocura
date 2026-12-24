"""M9, simulated only: where a document's bytes are kept and what is checked before they go in or come out.

`SyntheticStore` keeps made-up test documents in PostgreSQL. It does NOT encrypt, so it refuses every file that does not
carry the synthetic marker. A real store is another class with the same three methods that encrypts at rest; the
options are in docs/v2s/M9-WIRING.md. Files have random ids. There is no path or file name anywhere.
"""
import hashlib
from uuid import uuid4

MARKER = b"VOCURA SYNTHETIC TEST DOCUMENT"
INFECTED = b"VOCURA TEST INFECTED FILE"  # what the fake scanner calls a virus
MAX_BYTES = 1_000_000


class Refuse(Exception):
    """A document command that must not go on. `reason` is a fixed code from documents.REASONS, safe to log."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def is_pdf(content):
    return content.startswith(b"%PDF-") and b"%%EOF" in content[-1024:]


def is_text(content):
    try:
        return all(ch.isprintable() or ch in "\r\n\t" for ch in content.decode())
    except UnicodeDecodeError:
        return False


TYPES = {"application/pdf": is_pdf, "text/plain": is_text}


def check(content, media_type):
    """The bytes must be what the type says, not only claim it."""
    if not 0 < len(content) <= MAX_BYTES:
        raise Refuse("size")
    if media_type not in TYPES or not TYPES[media_type](content):
        raise Refuse("type")


class FakeScanner:
    """Stands in for a real virus scanner. It only knows the test pattern."""

    def scan(self, content):
        return "infected" if INFECTED in content else "clean"


def scan(scanner, content):
    """Only the exact answer "clean" passes. An error, silence or an unknown answer counts as not scanned."""
    try:
        verdict = scanner.scan(content)
    except Exception:
        verdict = None
    if verdict != "clean":
        raise Refuse("infected" if verdict == "infected" else "scan_unavailable")


class SyntheticStore:
    encrypted = False

    def put(self, db, content):
        if MARKER not in content:
            raise Refuse("not_synthetic")
        file_id = uuid4()
        db.execute("INSERT INTO document_files(file_id,content,sha256) VALUES (%s,%s,%s)",
                   (file_id, content, hashlib.sha256(content).hexdigest()))
        return file_id

    def get(self, db, file_id):
        row = db.execute("SELECT content,sha256 FROM document_files WHERE file_id=%s", (file_id,)).fetchone()
        if not row or hashlib.sha256(row["content"]).hexdigest() != row["sha256"]:
            raise Refuse("file_damaged")
        return bytes(row["content"])

    def delete(self, db, file_ids):
        db.execute("DELETE FROM document_files WHERE file_id=ANY(%s)", (file_ids,))
