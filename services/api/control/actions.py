"""The effects the reducer may ask for. Nothing here performs them."""

EFFECTS = {
    "event.rejected": {"reason"},
    "turn.process": {"turn_id", "generation"},
    "playback.play": {"response_id", "generation"},
    "playback.stop": {"generation"},
    "offer.readback": {"offer_id", "offer_revision"},
    "operation.send": {"operation_id", "tool", "digest"},
    "operation.reconcile": {"operation_id"},
    "staff.request": {"reason", "urgent"},
    "review.open": {"reason"},
    "assistant.mute": set(),
    "assistant.unmute": set(),
    "media.close": set(),
    "snapshot.refresh": set(),
}


def effect(effect_id, kind, **fields):
    """Build one effect. An unknown kind, or a missing or extra field, is a programming error."""
    if kind not in EFFECTS:
        raise ValueError(f"unknown effect kind: {kind}")
    if set(fields) != EFFECTS[kind]:
        raise ValueError(f"wrong fields for {kind}: {sorted(fields)}")
    return {"id": effect_id, "kind": kind, **fields}
