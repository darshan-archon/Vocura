# M7: what is still not wired

Everything else is in the code. The design is in `M7-DESIGN.md`.

## Tapped times and suggestions (`services/voice/worker.py`)
**Connected since the 4.0 branch was joined** (see `docs/MERGE-2.0-PLUS.md`): the worker listens first and then announces `vocura.ask`. The two steps below
describe what it does. The page offers taps only while the agent participant has the attribute
`vocura.ask` = `1`. Do both steps in one change, so that the page never offers a tap that nobody hears:

1. Register a `data_received` listener that accepts only topic `vocura.ask` from the patient's own identity, limits the
   text (the team's `pressed` in `.runtime/v2s/charan/services/voice/worker.py` reads 600 bytes and keeps 200 characters),
   does nothing while a person controls the call or the transfer state is unknown, and passes the text through
   `on_user_turn_completed`, so that safety checks run first as for spoken words. A tap never books by itself.
2. Only after the listener is registered: `await ctx.room.local_participant.set_attributes({"vocura.ask": "1"})`.
   The worker's token must allow it to update its own metadata; check this on a real room.
