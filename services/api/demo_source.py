"""Standalone synthetic lab or billing source. The HTTP interface is read-only."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import sqlite3

LABELS = {"lab": ("Processing","Ready for collection"), "billing": ("Processing","Payment due","Settled")}
REFERENCE = re.compile(r"V-[0-9A-F]{10}")


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS records(reference TEXT PRIMARY KEY,status TEXT,updated_at TEXT)")


def update(path, reference, status):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT OR REPLACE INTO records VALUES(?,?,?)",
                   (reference,status,datetime.now(timezone.utc).isoformat()))


def server(path, address):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            prefix = "/visits/"
            reference = self.path.removeprefix(prefix)
            if not self.path.startswith(prefix) or not REFERENCE.fullmatch(reference):
                self.send_error(404)
                return
            with closing(sqlite3.connect(path)) as db:
                row = db.execute("SELECT status,updated_at FROM records WHERE reference=?",(reference,)).fetchone()
            if not row:
                self.send_error(404)
                return
            data = json.dumps(dict(reference=reference,status=row[0],updated_at=row[1])).encode()
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    return ThreadingHTTPServer(address,Handler)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest="command",required=True)
    commands.add_parser("serve")
    edit=commands.add_parser("set")
    edit.add_argument("reference")
    edit.add_argument("status",choices=LABELS[os.environ["SOURCE_KIND"]])
    args=parser.parse_args()
    path="/data/status.db"
    initialize(path)
    if args.command=="set":
        if not REFERENCE.fullmatch(args.reference):
            parser.error("Use a synthetic Vocura visit reference")
        update(path,args.reference,args.status)
    else:
        with server(path,("",8080)) as source:
            source.serve_forever()
