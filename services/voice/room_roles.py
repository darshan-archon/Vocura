"""Media roles bound to the call name in the server-issued room grants."""
from uuid import UUID


def room_role(identity, call):
    if identity in (prefix+call for prefix in ("staff-", "staff-desk-", "staff-nurse-", "staff-supervisor-")):
        return "takeover"
    mode, _, suffix = identity.partition("-")
    if mode in ("listen", "join", "staff") and suffix.endswith("-"+call):
        try:
            UUID(suffix[:-len(call)-1])
            return "takeover" if mode == "staff" else mode
        except ValueError:
            pass
    return None
