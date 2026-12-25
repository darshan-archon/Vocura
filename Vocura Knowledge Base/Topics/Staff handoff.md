---
title: Staff handoff
tags:
  - vocura/workflow
---

# Staff handoff

When someone asks for a person, or the call needs urgent attention, the [[Reception API]] creates a desk request. Staff acceptance claims the call. The connected microphone is a later event, so the desk can distinguish someone claiming a request from the caller actually reaching them.

The [[Staff desk]] shows the episode while the [[Voice worker]] suppresses assistant speech during takeover. Failed connections can enter recovery or fallback. An explicit handback lets reception resume. For the distinction between routine help and urgent paging, see the false-alarm cases under [[Evaluation]].

## Sources

- [docs/RECOVERY_PASS.md](file:///D:/Vocura%202.0/docs/RECOVERY_PASS.md)
- [docs/v2s/evidence/CALM-CALLS.md](file:///D:/Vocura%202.0/docs/v2s/evidence/CALM-CALLS.md)
- [services/api/handoff_recovery.py](file:///D:/Vocura%202.0/services/api/handoff_recovery.py)
- [services/api/test_takeover.py](file:///D:/Vocura%202.0/services/api/test_takeover.py)
- [services/voice/test_takeover_media.py](file:///D:/Vocura%202.0/services/voice/test_takeover_media.py)
