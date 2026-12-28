"""The API with a made-up Google visitor, for account.mjs only. Everything behind the sign-in is the real thing:
the record match, the synthetic hospital and the visits. Never part of an image."""
import base64
import os
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import Header, HTTPException

key = ec.generate_private_key(ec.SECP256R1())
enc = lambda data: base64.urlsafe_b64encode(data).decode().rstrip("=")
os.environ.update(SUPABASE_URL="https://example.supabase.co", SUPABASE_PUBLISHABLE_KEY="sb_publishable_synthetic_test_only",
                  VAPID_CONTACT="mailto:dev@example.com", VAPID_PRIVATE_KEY=enc(key.private_numbers().private_value.to_bytes(32, "big")),
                  VAPID_PUBLIC_KEY=enc(key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)))

import account  # noqa: E402
import v4  # noqa: E402
import whatsapp  # noqa: E402
from main import app  # noqa: E402


def visitor(authorization: str = Header("")):
    kind, _, subject = authorization.partition("synthetic-session-")        # a new visitor for each walk through
    if authorization.startswith("Bearer phone-"):
        return account.phone_visitor(authorization.removeprefix("Bearer "))
    if kind != "Bearer ":
        raise HTTPException(401)
    return {"subject": str(UUID(subject)), "email": "asha.patient@example.com", "name": "Asha Kulkarni",
            "picture": "https://lh3.googleusercontent.com/a/synthetic"}


app.dependency_overrides[v4.visitor] = visitor
whatsapp.number = lambda: "15550100199"        # a number for the page to show; nothing is ever sent
