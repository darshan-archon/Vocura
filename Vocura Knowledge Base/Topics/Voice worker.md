---
title: Voice worker
tags:
  - vocura/service
---

# Voice worker

The LiveKit worker joins the caller’s room, collects a completed utterance, and delivers the turn to the [[Reception API]]. It plays the returned reply. When a response is lost, the delivery helper looks up the outcome using the turn identifier.

[[Speech providers]] supply recognition and synthesis. The worker tracks interruption so a caller speaking over an offer can be handled separately from an explicit confirmation. During [[Staff handoff]], room roles and takeover state determine when the assistant falls silent.

## Sources

- [services/voice/worker.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/worker.py)
- [services/voice/outcome.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/outcome.py)
- [services/voice/room_roles.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/room_roles.py)
- [services/voice/test_takeover_media.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/test_takeover_media.py)
