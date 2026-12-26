---
title: Staff handoff
tags:
  - vocura/workflow
---

# Staff handoff

When someone asks for a person, or the call needs urgent attention, the [[Reception API]] creates a desk request. Staff acceptance claims the call. The connected microphone is a later event, so the desk can distinguish someone claiming a request from the caller actually reaching them.

The [[Staff desk]] shows the episode while the [[Voice worker]] suppresses assistant speech during takeover. Failed connections can enter recovery or fallback. An explicit handback lets reception resume. For the distinction between routine help and urgent paging, see the false-alarm cases under [[Evaluation]].

## Sources

- [docs/RECOVERY_PASS.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/RECOVERY_PASS.md)
- [docs/v2s/evidence/CALM-CALLS.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/v2s/evidence/CALM-CALLS.md)
- [services/api/handoff_recovery.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/handoff_recovery.py)
- [services/api/test_takeover.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/test_takeover.py)
- [services/voice/test_takeover_media.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/test_takeover_media.py)
