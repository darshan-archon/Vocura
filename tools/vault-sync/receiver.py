"""Local GitHub push receiver for the Vocura Obsidian vault (Python 3.11+)."""

import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import threading
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import UUID

from refresh import BRANCH, REPOSITORY, refresh


DATA = Path(os.environ["LOCALAPPDATA"]) / "VocuraVaultSync"
PORT = 47831
MAX_BODY = 25 * 1024 * 1024


class Inbox:
    def __init__(self, location):
        self.location = location
        self.ready = threading.Event()
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS deliveries "
                       "(id TEXT PRIMARY KEY, done INTEGER NOT NULL DEFAULT 0)")
            if db.execute("SELECT 1 FROM deliveries WHERE done=0 LIMIT 1").fetchone():
                self.ready.set()

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.location, timeout=15)) as connection, connection:
            yield connection

    def accept(self, delivery):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO deliveries(id) VALUES (?)", (delivery,))
            pending = db.execute("SELECT done=0 FROM deliveries WHERE id=?", (delivery,)).fetchone()[0]
        if pending:
            self.ready.set()

    def work(self, sync):
        while self.ready.wait():
            self.ready.clear()
            with self.connect() as db:
                batch = db.execute("SELECT id FROM deliveries WHERE done=0").fetchall()
            if not batch:
                continue
            try:
                sync()
                with self.connect() as db:
                    db.executemany("UPDATE deliveries SET done=1 WHERE id=?", batch)
            except Exception:
                logging.exception("Refresh pending. Retry on redelivery, another push or receiver restart.")


def handle_event(headers, body, secret, inbox):
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    supplied = headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        return 403
    try:
        event = json.loads(body)
        if not isinstance(event, dict) or not isinstance(event.get("repository"), dict):
            return 400
        if event["repository"].get("full_name") != REPOSITORY:
            return 204
        if headers.get("X-GitHub-Event") == "ping":
            return 200
        if (headers.get("X-GitHub-Event") != "push" or event.get("ref") != "refs/heads/" + BRANCH
                or event.get("deleted") or event.get("after") == "0" * 40):
            return 204
        if not re.fullmatch("[0-9a-f]{40}", str(event.get("after", ""))):
            return 400
        delivery = str(UUID(headers.get("X-GitHub-Delivery", "")))
    except (ValueError, UnicodeError, TypeError):
        return 400
    inbox.accept(delivery)
    return 202


class Server(HTTPServer):
    def get_request(self):
        client, address = super().get_request()
        client.settimeout(10)
        return client, address


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/github/push":
            return self.reply(404)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.reply(411)
        if not 0 < length <= MAX_BODY:
            return self.reply(413)
        self.connection.settimeout(10)
        body = self.rfile.read(length)
        if len(body) != length:
            return self.reply(400)
        status = handle_event(self.headers, body, self.server.secret, self.server.inbox)
        if status == 200 and self.headers.get("X-GitHub-Event") == "ping":
            (DATA / "github-ping.txt").touch()
            logging.info("Verified signed repository ping.")
        self.reply(status)

    def reply(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    logging.basicConfig(filename=DATA / "receiver.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    with Server(("127.0.0.1", PORT), Handler) as server:
        server.secret = (DATA / "webhook.secret").read_bytes().strip()
        if len(server.secret) < 32:
            raise RuntimeError("Missing webhook signing secret")
        server.inbox = Inbox(DATA / "deliveries.sqlite")
        threading.Thread(target=server.inbox.work, args=(lambda: refresh(DATA),), daemon=True).start()
        logging.info("Listening on 127.0.0.1:%s", PORT)
        server.serve_forever()
