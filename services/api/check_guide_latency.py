"""Profile real guide turns against disposable PostgreSQL state and a warm Ollama.
Print only fixture labels, timings, counts and source checks. No caller text.
"""
import json
import statistics
import unittest
from time import perf_counter_ns
from unittest.mock import patch
from uuid import uuid4

import httpx

import knowledge
from main import booking_intent
from test_escalation import ReceptionApiCase
from test_hospital_guide import PROBES


class Profile(ReceptionApiCase):
    def test_guide(self):
        # Same warm-up for each run, excluded from the observations.
        booking_intent("Where is the reception desk?")
        rows = []
        for key, en, hi, mixed in PROBES:
            for label, language, question in (("en", "en-IN", en), ("hi", "hi-IN", hi), ("mixed", "hi-IN", mixed)):
                with self.subTest(fact=key, language=label):
                    self.call = uuid4()
                    self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call, language))
                    row = self.measure(question)
                    source = self.db.execute("""SELECT s.fact_key,s.lang FROM answer_sources a
                        JOIN knowledge_sections s USING(doc_id,version,heading) WHERE a.call_id=%s""",
                        (self.call,)).fetchall()
                    ok = source == [(key, language[:2])]
                    print(json.dumps(dict(fact=key, language=label, correct=ok, **row)), flush=True)
                    rows.append(row)
                    self.assertTrue(ok)
                    self.assertGreater(row["select_ms"], 0)
        print("median", json.dumps({k: round(statistics.median(r[k] for r in rows), 2) for k in rows[0]}))

    def measure(self, question):
        row = dict(retrieval_ms=0, preparation_ms=0, intent_ms=0, select_ms=0,
                   prompt_ms=0, decode_ms=0, load_ms=0, prompt_tokens=0, generated_tokens=0)
        original_answer, send = knowledge._answer, httpx.Client.send
        selecting = False

        class TimedDB:
            def __init__(self, db):
                self.db = db

            def transaction(self):
                return self.db.transaction()

            def execute(self, sql, *args):
                t = perf_counter_ns()
                cursor = self.db.execute(sql, *args)
                if not sql.startswith("INSERT"):
                    row["retrieval_ms"] += (perf_counter_ns() - t) / 1e6
                return cursor

        # The orchestrator can defer a model request and re-enter retrieval
        # after the network call. Count both passes without timing intent as selection.
        pick = knowledge.pick

        def answer(db, *args):
            before = row["retrieval_ms"] + row["select_ms"]
            started = perf_counter_ns()
            try:
                return original_answer(TimedDB(db), *args)
            finally:
                elapsed = (perf_counter_ns() - started) / 1e6
                row["preparation_ms"] += elapsed - (row["retrieval_ms"] + row["select_ms"] - before)

        def selector(*args, **kwargs):
            nonlocal selecting
            selecting = True
            try:
                return pick(*args, **kwargs)
            finally:
                selecting = False

        def measured_send(client, request, **kwargs):
            if request.url.path != "/api/chat":
                return send(client, request, **kwargs)
            t = perf_counter_ns()
            response = send(client, request, **kwargs)
            row["select_ms" if selecting else "intent_ms"] += (perf_counter_ns() - t) / 1e6
            stats = response.json()
            for metric, field in (("prompt_ms", "prompt_eval"), ("decode_ms", "eval"), ("load_ms", "load")):
                row[metric] += stats[field + "_duration"] / 1e6
            row["prompt_tokens"] += stats.get("prompt_eval_count", 0)
            row["generated_tokens"] += stats["eval_count"]
            return response

        with patch("main.booking_intent", booking_intent), patch.object(knowledge, "_answer", answer), \
                patch.object(knowledge, "pick", selector), patch.object(httpx.Client, "send", measured_send):
            t = perf_counter_ns()
            self.turn(question)
            row["turn_ms"] = (perf_counter_ns() - t) / 1e6
        row["api_other_ms"] = row["turn_ms"] - sum(row[k] for k in (
            "retrieval_ms", "preparation_ms", "intent_ms", "select_ms"))
        return {k: round(v, 3) for k, v in row.items()}


if __name__ == "__main__":
    unittest.main()
