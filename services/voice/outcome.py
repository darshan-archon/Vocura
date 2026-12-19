"""Bound voice turn delivery and recover committed replies by the original turn ID."""
import asyncio
import logging

import httpx

# Includes the API's default 14s model budget and time for hospital I/O.
# Outcomes have their own short deadline even if the POST budget is spent.
TURN_SECONDS = 20
LOOKUP_SECONDS = 6
FALLBACK = ("I couldn't confirm that request. Please contact hospital staff directly for help.",
            "आपके अनुरोध की पुष्टि नहीं हो सकी। कृपया मदद के लिए सीधे अस्पताल के स्टाफ से संपर्क करें।")


def reply_data(response):
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("reply"), str):
        raise ValueError("Invalid turn reply")
    return data


async def _recover(client, call_id, turn_id, headers, hindi, voice):
    """Read only the original outcome. Never infer a booking or a successful handoff."""
    try:
        async with asyncio.timeout(LOOKUP_SECONDS):
            response = await client.get(f"http://api:8000/internal/calls/{call_id}/outcome",
                                        params={"turn_id": turn_id, **({"voice": "true"} if voice else {})}, headers=headers, timeout=LOOKUP_SECONDS)
            response.raise_for_status()
            data = reply_data(response)
            if data.get("status") not in ("succeeded", "failed", "none", "pending", "unknown"):
                raise ValueError("Invalid outcome status")
            return data
    except (httpx.HTTPError, ValueError, TimeoutError):
        logging.warning("Voice turn outcome unavailable")
        return {"reply": FALLBACK[hindi]}


async def recovered_reply(client, call_id, turn_id, headers, hindi):
    return (await _recover(client, call_id, turn_id, headers, hindi, False))["reply"]


async def deliver_turn(client, body, headers, hindi, interrupted, on_result=None):
    """Return (reply, awaiting_digits). None leaves the existing VAD setting alone."""
    try:
        async with asyncio.timeout(TURN_SECONDS):
            for attempt in range(2):
                if interrupted():
                    return "", None
                try:
                    response = await client.post("http://api:8000/internal/turn", json=body, headers=headers)
                    response.raise_for_status()
                    data = reply_data(response)
                    if on_result:
                        on_result(data)
                    digits = data.get("awaiting_digits", False)
                    return data["reply"], digits if isinstance(digits, bool) else None
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    if 400 <= status < 500 and status != 408:
                        # A 409 can refer to another text under the same ID.
                        # An outcome lookup does not check the text fingerprint.
                        logging.warning("Voice turn rejected (HTTP %d)", status)
                        return FALLBACK[hindi], None
                    if status not in (502, 504):
                        break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                    pass
                except (httpx.HTTPError, ValueError):
                    # A read failure or malformed success may follow a commit.
                    break
                if not attempt and not interrupted():
                    await asyncio.sleep(0.2)
    except TimeoutError:
        pass
    if interrupted():
        return "", None
    logging.warning("Checking voice turn outcome after uncertain delivery")
    data = await _recover(client, body["call_id"], body["turn_id"], headers, hindi, body.get("bilingual") is True)
    if interrupted():
        return "", None
    # Older servers, unknown outcomes and unconfirmed writes have no
    # authoritative controls. Keep the worker's prior privacy settings.
    digits = data.get("awaiting_digits")
    if (data.get("status") in ("none", "succeeded", "failed") and isinstance(digits, bool)
            and isinstance(data.get("pending_offer"), bool) and isinstance(data.get("triage"), bool)
            and data.get("language") in ("hi-IN", "en-IN")):
        if on_result:
            on_result(data)
        return data["reply"], digits
    return data["reply"], None
