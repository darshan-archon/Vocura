# Proposed change to CLAUDE.md for M6

Not applied. The owner decides. It is only needed if the event engine with `V2S_NATURAL_REPLIES=1` is accepted.

**Replace this bullet**

> - **The model cannot book or state facts.** It classifies free speech, picks public lookups and reviewed passages, and may add one short courtesy phrase or question that passes the checks in `desk_dialogue.py` (`social`, `valid_question`). All other reply text comes from code or reviewed guides. Model output must never reach a write or a consent check.

**with**

> - **The model cannot book or state facts.** It classifies free speech, picks public lookups and reviewed passages, and may add one short courtesy phrase or question that passes the checks in `desk_dialogue.py` (`social`, `valid_question`). In an event call with natural replies, it names one meaning and up to three public topics from closed lists (`reception/planner.py`) and writes no words. All other reply text comes from code or reviewed guides. Model output must never reach a write or a consent check.

**In the next bullet, after** "Hindi replies live in `services/api/hindi_replies.txt`."**, add**

> The event engine's own lines stand beside their English in `services/api/reception/planner.py`.
