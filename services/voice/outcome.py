"""Recover what a turn became when its HTTP response never reached the worker."""
import httpx

FALLBACK = ("I could not verify the booking status. Please say speak to staff and they will check.",
            "बुकिंग की स्थिति सत्यापित नहीं हो सकी। कृपया कहें, स्टाफ से बात कराएँ, वे जाँच कर देंगे।")


async def recovered_reply(client, call_id, turn_id, headers, hindi):
    """Ask the API for the stored outcome. Its reply is the real answer when the turn committed, and otherwise
    says the outcome is unconfirmed, that no new booking will be made, and offers staff. Only an unreachable API
    falls back to the generic apology. The turn is never re-sent here, so nothing can book twice."""
    try:
        response = await client.get(f"http://api:8000/internal/calls/{call_id}/outcome",
                                    params={"turn_id": turn_id}, headers=headers, timeout=10)
        response.raise_for_status()
        return response.json()["reply"]
    except (httpx.HTTPError, KeyError, ValueError):
        return FALLBACK[hindi]
