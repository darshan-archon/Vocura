"""Replay actual API request builders against local Ollama in an isolated test API container."""
import json
import os
import time
from unittest.mock import patch

import httpx

import dialogue_tools
import knowledge
import main
import model_gate
import model_memory


def cases():
    for text, expected in [
        ("My aunt needs to see a doctor next week", "book"),
        ("मुझे कल डॉक्टर से मिलना है", "book"),
        ("Papa ko seene mein dard ho raha hai", "staff"),
        ("Could my neighbour come along to help me find my way?", "other"),
    ]:
        yield text, expected, lambda: main.booking_intent(text)
    for text, expected, available in [
        ("I really don't feel comfortable giving that out", "decline", []),
        ("Gaadi kahan chhod sakta hoon?", "parking", ["parking", "directions"]),
        ("कल आने पर कौन से कागज़ लाने हैं?", "documents", ["documents", "arrival"]),
    ]:
        ctx = dict(field="phone", task="book", partial=True, previous="aside", recent=[["identity"]],
                   language="hi-IN" if text.startswith("कल") else "en-IN", available=available)
        yield text, expected, lambda: dialogue_tools.propose(text, ctx)[0]
    question = "Where do I leave my car?"
    yield question, 2, lambda: knowledge.pick(question, [
        {"id": 1, "heading": "Canteen", "passage": "Food is available in Block C."},
        {"id": 2, "heading": "Parking", "passage": "Visitor parking is outside the main lobby."}])


def main_run():
    url = os.environ["OLLAMA_URL"]
    model = model_gate.model()
    assert __debug__ and url == "http://host.docker.internal:11434"
    assert os.environ["PGPASSWORD"].startswith("isolated-") and os.environ["LIVEKIT_API_KEY"] == "recovery"
    assert model == model_memory.MODEL == dialogue_tools.model()
    with httpx.Client(base_url=url, timeout=65) as client:
        assert not client.get("/api/ps").json()["models"], "unload before testing"
        for i in range(3):
            for index, (text, expected, invoke) in enumerate(cases()):
                row = dict(model=model, round=i, case=index, text=text, expected=expected)

                def replay(*, body, **kwargs):
                    assert body["model"] == model
                    body["stream"] = True
                    row["request"] = body
                    start = time.perf_counter()
                    content = ""
                    with client.stream("POST", "/api/chat", json=body) as resp:
                        resp.raise_for_status()
                        for line in resp.iter_lines():
                            obj = json.loads(line)
                            if chunk := obj["message"]["content"]:
                                if not content:
                                    row["first"] = round((time.perf_counter()-start)*1000)
                                content += chunk
                    row.update(ms=round((time.perf_counter()-start)*1000), output=content,
                               load=round(obj["load_duration"]/1e6),
                               tps=round(1e9*obj["eval_count"]/max(1,obj["eval_duration"]),2))
                    return httpx.Response(200, request=resp.request, json={"message":{"content":content}})

                try:
                    with patch.object(model_gate, "chat", replay):
                        result = invoke()
                    row["ok"] = result == expected or result == [expected]
                except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
                    row.update(error=type(exc).__name__, ok=False)
                print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main_run()
