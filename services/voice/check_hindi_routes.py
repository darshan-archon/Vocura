"""Synthetic Hindi speech through local ASR, real API turns and the isolated staff queue."""
import os
import time
from uuid import uuid4

import httpx
from livekit import rtc

from local_speech import LocalRecognizer, load_models


CASES = [
    ("urgent", "मेरे सीने में दर्द है।"),
    ("urgent", "मुझे सांस नहीं आ रही है।"),
    ("urgent", "मुझे साँस लेने में प्रॉब्लम है।"),
    ("urgent", "मुझे चेस्ट पेन है।"),
    ("review", "मुझे खांसी है।"),
    ("review", "मेरे सीने में दर्द नहीं है।"),
    ("review", "मेरा इमरजेंसी कॉन्टैक्ट बदलना है।"),
    ("staff", "मुझे नर्स से बात करनी है।"),
    ("verify", "मेरा अपॉइंटमेंट बदलना है।"),
]


def replay(client, transcript, expected):
    admission = client.post("/api/calls", json={"language": "hi-IN"})
    if admission.status_code == 429:
        time.sleep(61)  # allow a full address window after other media cases
        admission = client.post("/api/calls", json={"language": "hi-IN"})
    admission.raise_for_status()
    data = admission.json()
    call = data["call"]
    try:
        assert data.get("token") and transcript
        response = client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                               json={"call_id": call, "turn_id":str(uuid4()), "text": transcript})
        response.raise_for_status()
        reply = response.json()["reply"]
        queue = client.get("/api/staff/handoffs")
        queue.raise_for_status()
        matching = [item for item in queue.json() if item["call"] == call]
        if expected == "verify":
            assert not matching and "अलग बोलें" in reply
            return
        assert len(matching) == 1
        item = matching[0]
        assert item["reason"] != "Safety screening unavailable"
        assert (item["urgency"] == "Urgent") == (expected == "urgent")
        if expected == "staff":
            assert item["reason"] == "Caller requested staff"
    finally:
        client.post(f"/api/calls/{call}/end", json={"secret": data["close_secret"]}).raise_for_status()


def main():
    if (os.getenv("STT_PROVIDER"), os.getenv("TEST_STAFF_LOGIN")) != ("local", "trial1"):
        raise SystemExit("Use the disposable speech test stack")
    decoder, voices = load_models()
    stt = LocalRecognizer("hi-IN", decoder)
    voice = voices["hi"]
    failures = 0
    with httpx.Client(base_url="http://api:8000", timeout=50) as client:
        for i, (expected, phrase) in enumerate(CASES, 1):
            data = b"".join(c.audio_int16_bytes for c in voice.synthesize(phrase))
            frame = rtc.AudioFrame(data, voice.config.sample_rate, 1, len(data)//2)
            text = stt.decode(frame).text
            try:
                replay(client, text, expected)
            except AssertionError:
                # Only the synthetic probe is ever printed.
                print("FAIL synthetic", i, expected, repr(text), flush=True)
                failures += 1
            else:
                print("PASS synthetic", i, expected, flush=True)
    if failures:
        raise SystemExit(f"{failures} failed Hindi speech routes")


if __name__ == "__main__":
    main()
