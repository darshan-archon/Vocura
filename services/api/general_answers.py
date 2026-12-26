"""Reviewed public definitions shared by the offline simulation and restricted
Groq provider. Admission identifies a concept. It never authorizes egress.
"""
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

# Each pair is a closed, non-clinical proposition. New concepts require review.
CONCEPTS = {
    ("eclipse", "en-IN"): ("What is an eclipse?", "An eclipse happens when one object in space blocks light from another."),
    ("eclipse", "hi-IN"): ("ग्रहण क्या है?", "जब अंतरिक्ष में एक पिंड दूसरे पिंड की रोशनी रोकता है, तो ग्रहण होता है।"),
    ("triangle", "en-IN"): ("What is a triangle?", "A triangle is a shape with three straight sides."),
    ("triangle", "hi-IN"): ("त्रिभुज क्या है?", "त्रिभुज तीन सीधी भुजाओं वाली आकृति है।"),
}
ABSTAIN = {"en-IN":"I can't verify that answer. I can help with hospital questions.",
           "hi-IN":"मैं उस जवाब की पुष्टि नहीं कर सकती। अस्पताल के बारे में क्या जानना चाहेंगे?"}


@dataclass(frozen=True)
class Decision:
    route: str
    reason: str
    concept: str = ""
    language: str = ""
    scope: str = "local"
    tools: tuple = ()
    attempts: int = 0
    deadline: float = 0


def admit(text, language, *, clean, screened):
    # Never split, translate, remove private fragments or trust a classifier
    # to make a public question out of the caller's free text.
    if not clean or not screened:
        return Decision("local", "context")
    for (key, lang), (question, _) in CONCEPTS.items():
        if language == lang and text.strip().lower().rstrip("?।") == question.lower().rstrip("?"):
            return Decision("simulation", "standalone", key, lang, "public", (), 1, 1.8)
    return Decision("local", "unsupported")


@dataclass(frozen=True)
class Result:
    status: str
    text: str
    finish: str
    model: str
    tokens: int | None
    ms: int


def request_body(key, lang, model):
    question = CONCEPTS[key, lang][0]
    schema = {"type":"object", "required":["status","language","answer"],
              "additionalProperties":False, "properties":{
                  "status":{"type":"string", "enum":["answer","abstain"]},
                  "language":{"type":"string","enum":[lang]}, "answer":{"type":"string"}}}
    return {"model": model, "stream": False, "max_completion_tokens": 256, "reasoning_effort":"low",
            "response_format":{"type":"json_schema", "json_schema":{"name":"public_answer","strict":True,"schema":schema}},
            "messages":[{"role":"system","content":"Give one simple definition in " + lang + " or abstain."},
                        {"role":"user","content":question}]}


def unique(entries):
    if len(dict(entries)) != len(entries):
        raise ValueError("duplicate field")
    return dict(entries)


def delay(header):
    try:
        if header.isdigit():
            return max(1, int(header))
        return max(1, (parsedate_to_datetime(header)-datetime.now(timezone.utc)).total_seconds())
    except (ValueError, OverflowError, TypeError):
        return 60


class Simulation:
    """Offline, single-process fixture. No keys, no tools, no billable traffic.
    Reserve the whole allowed window before dispatch. Don't refund an unknown."""
    charge = 512

    def __init__(self, transport, tokens=0, *, model="openai/gpt-oss-20b", clock=time.monotonic):
        if type(transport) is not httpx.MockTransport or model not in ("openai/gpt-oss-20b","openai/gpt-oss-120b"):
            raise ValueError("Unapproved simulation")
        self.transport, self.model, self.clock = transport, model, clock
        self.tokens = tokens
        self.lock = threading.Lock()
        self.inflight = 0
        self.blocked = 0
        self.failures = []

    def ask(self, key, lang, timeout):
        start = self.clock()
        def result(status, text="", finish="", used=None):
            return Result(status,text,finish,self.model,used,round(1000*(self.clock()-start)))
        with self.lock:
            if (timeout <= 0 or self.tokens < self.charge or self.blocked > start
                    or self.inflight >= (1 if self.blocked else 2)):
                return result("unavailable")
            self.tokens -= self.charge
            self.inflight += 1
        failed = True
        try:
            body = request_body(key,lang,self.model)
            with httpx.Client(transport=self.transport, trust_env=False, follow_redirects=False,
                              timeout=httpx.Timeout(timeout,connect=min(.4,timeout))) as client:
                response = client.post("https://api.groq.com/openai/v1/chat/completions",json=body)
            if response.status_code != 200:
                with self.lock:
                    if response.status_code == 429:
                        self.blocked = max(self.blocked, self.clock()+delay(response.headers.get("retry-after","")))
                    elif 400 <= response.status_code < 500:
                        self.blocked = float("inf")
                return result("unavailable")
            if self.clock()-start >= timeout or len(response.content) > 8192:
                return result("invalid")
            raw = json.loads(response.content, object_pairs_hook=unique)
            choice, = raw["choices"]
            used = raw["usage"]["total_tokens"]
            message = choice["message"]
            if (type(used) is not int or not 0 < used <= self.charge or raw.get("model") != self.model
                    or choice["finish_reason"] != "stop" or message.get("tool_calls")
                    or message.get("refusal") or not isinstance(message["content"], str)):
                return result("invalid")
            data = json.loads(message["content"],object_pairs_hook=unique)
            if not isinstance(data,dict) or set(data) != {"language","status","answer"} or data["language"] != lang:
                return result("invalid")
            # Schema alone can't validate a fact. Deliberately narrow until
            # independent evaluation supports more than the approved sentence.
            if data["status"] == "answer" and data["answer"] == CONCEPTS[key,lang][1]:
                outcome = result("answer",data["answer"],"stop",used)
            elif data["status"] == "abstain" and data["answer"] == "":
                outcome = result("abstain","","stop",used)
            else:
                return result("invalid")
            with self.lock:
                self.tokens += self.charge-used
                if self.blocked <= start:
                    self.blocked = 0
            failed = False
            return outcome
        except (KeyError, ValueError, TypeError, AttributeError, httpx.HTTPError, RecursionError):
            return result("unavailable")
        finally:
            with self.lock:
                now = self.clock()
                self.inflight -= 1
                self.failures = [t for t in self.failures if now-t < 30]
                if failed:
                    self.failures.append(now)
                    if len(self.failures) >= 3 or 0 < self.blocked <= start:
                        self.blocked = max(self.blocked, now+60)


# Tests may inject an offline provider. This fixture never selects a live transport.
simulation = None
