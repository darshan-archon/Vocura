"""Model roles, the typed request and result, and the providers that can serve them.

The local model is reached through model_gate, which is passed in: this package imports no HTTP client, and the gate's
queue, turn budget and breaker stay the only ones for that model. External adapters live outside this package.
"""
import contextlib
import json
import uuid
from dataclasses import dataclass, field

ROLES = ("classify", "select_evidence", "clarify", "plan", "compose", "warm")


class Failed(Exception):
    """A typed outcome code, never provider text. `sent` says whether anything reached the provider."""

    def __init__(self, code, sent=False, units=None):
        super().__init__(code)
        self.code, self.sent, self.units = code, sent, units


@dataclass(frozen=True)
class Request:
    role: str
    messages: tuple = ()
    schema: object = None  # None means plain text; otherwise the reply must be JSON
    max_tokens: int = 0
    deadline: float = None  # on the router's clock
    # Read again before every send, because the call can turn private after the request was built.
    policy: object = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    call_id: str = ""
    language: str = "en-IN"
    prompt_version: str = ""
    evidence_version: str = ""

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError("Unknown model role")


@dataclass(frozen=True)
class Result:
    value: object
    provider: str
    model_version: str
    usage: dict  # billable units and cost in micro-units
    duration_ms: int
    outcome: str  # ok, or fallback when an earlier attempt failed


@dataclass(frozen=True)
class Info:
    name: str
    roles: frozenset
    models: tuple
    remote: bool
    needs_key: bool = False
    languages: frozenset = frozenset({"en-IN", "hi-IN"})
    price: int = 0  # micro-units per billed unit
    gated: bool = False  # has its own breaker, so the router adds none


class Registry:
    def __init__(self, *adapters):
        self.adapters = {adapter.info.name: adapter for adapter in adapters}

    def get(self, name):
        return self.adapters.get(name)


def status_code(status):
    return {429: "rate_limited", 402: "quota_exhausted", 401: "auth", 403: "auth"}.get(status, "unavailable")


class OllamaLocal:
    keys = ()

    def __init__(self, gate, verify=lambda: True, models=("qwen3.5:4b", "qwen2.5:3b")):
        self.gate, self.verify = gate, verify
        self.info = Info("ollama", frozenset(ROLES), tuple(models), remote=False, gated=True)

    def units(self, request):
        return 0

    def ready(self, model):
        try:
            response = self.gate.httpx.get(self.gate.os.environ["OLLAMA_URL"] + "/api/tags", timeout=5,
                                           verify=self.verify())
            response.raise_for_status()
            return model in [entry["name"] for entry in response.json()["models"]]
        except Exception:
            return False

    def send(self, request, model, key, timeout):
        """Return (reply text, billed units)."""
        gate = self.gate
        if request.role == "warm":
            gate.warm(model)
            return "", 0
        body = {"model": model, "think": False, "stream": False, "messages": list(request.messages),
                "options": {"temperature": 0, "num_predict": request.max_tokens, **gate.OPTIONS}}
        if not gate.fits(request.messages, request.max_tokens):
            raise Failed("bad_response")
        if request.schema is not None:
            body["format"] = request.schema
        budget = contextlib.nullcontext()
        if timeout is not None:  # never extend the turn budget already running
            left = gate.remaining()
            budget = gate.turn_budget(timeout if left is None else min(left, timeout))
        try:
            with budget:
                response = gate.chat(body, verify=self.verify(),
                                     priority=gate.SCREEN if request.role == "classify" else gate.GUIDE)
        except gate.Busy:
            raise Failed("busy") from None
        except gate.Unavailable:
            raise Failed("circuit_open") from None
        except gate.httpx.TimeoutException:
            raise Failed("timeout", sent=True) from None
        except Exception:
            raise Failed("unavailable", sent=True) from None
        if response.status_code != 200:
            # Ollama answers 404 for a model that was never pulled.
            code = "not_ready" if response.status_code == 404 else status_code(response.status_code)
            raise Failed(code, sent=True)
        try:
            data = response.json()
            return data["message"]["content"], data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
        except Exception:
            raise Failed("bad_response", sent=True) from None


class FakeRemote:
    """Stands in for an external provider. `transport` returns (status, content, units) or raises."""

    def __init__(self, name, transport, *, price=0, keys=("fake-key",), models=("fake-1",)):
        self.transport, self.keys = transport, tuple(keys)
        self.info = Info(name, frozenset(ROLES) - {"warm"}, tuple(models), remote=True, needs_key=True, price=price)

    def units(self, request):
        """An upper bound: no tokenizer makes more tokens than there are bytes, and the reply is capped."""
        sent = json.dumps([list(request.messages), request.schema], ensure_ascii=False)
        return len(sent.encode()) + request.max_tokens

    def ready(self, model):
        return True

    def send(self, request, model, key, timeout):
        try:
            status, content, units = self.transport(self.info.name, request, model, key, timeout)
        except TimeoutError:
            raise Failed("timeout", sent=True) from None
        except Exception:
            raise Failed("unavailable", sent=True) from None
        if status != 200:
            raise Failed(status_code(status), sent=True)
        return content, units


def parse(request, content):
    if request.schema is None:
        if isinstance(content, str):
            return content
    else:
        try:
            return json.loads(content)
        except (TypeError, ValueError):
            pass
    raise Failed("bad_response", sent=True)
