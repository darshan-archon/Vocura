---
title: Reception API
tags:
  - vocura/service
---

# Reception API

The FastAPI service admits calls and processes turns. A single turn can answer from [[Approved hospital guides]], ask for [[Caller verification]], advance [[Doctor choice and booking]], or request [[Staff handoff]]. The API owns the decision to change an appointment.

The voice delivery helper posts to `/internal/turn`. Patient text also reaches `process_turn`. Engine selection is pinned at admission, so follow [[Event engine]] when investigating behavior specific to event or shadow calls. [[Deployment]] shows where the API stores call and desk state.

## Sources

- [services/api/main.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/main.py)
- [services/api/conversation.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/conversation.py)
- [services/voice/outcome.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/outcome.py)
- [docs/INTEGRATION.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/INTEGRATION.md)
