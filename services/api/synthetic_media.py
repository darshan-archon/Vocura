"""Test helper for transcript-only API journeys. No actual speech is measured.
Unclaimed synthetic calls report receipt only for a successful preceding reply.
Tests specifying owner_epoch (even None) or heard exercise the raw protocol.
"""
from fastapi.testclient import TestClient


class SpokenClient(TestClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.played = {}

    def post(self, url, **kwargs):
        data = kwargs.get("json")
        if (url != "/internal/turn" or not isinstance(data, dict) or "owner_epoch" in data
                or "heard" in data or not data.get("call_id") or not data.get("turn_id")):
            return super().post(url, **kwargs)
        call = str(data["call_id"])
        previous = self.played.get(call)
        if previous and previous != data["turn_id"]:
            interrupted = bool(data.get("interrupted"))
            kwargs["json"] = data | {"heard": {"turn_id": previous,
                "phase": "interrupted" if interrupted else "completed", "after_playout": not interrupted}}
        result = super().post(url, **kwargs)
        if result.status_code == 200 and result.json().get("reply"):
            self.played[call] = data["turn_id"]
        return result
