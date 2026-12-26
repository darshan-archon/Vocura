---
title: Event contract
tags:
  - vocura/contract
---

# Event contract

The canonical event definitions live in `contracts/v2`. The sync script copies them to the API reception package and voice engine package. The schema restricts cross-service event fields. Partial transcripts and raw speech boundaries stay inside the [[Voice worker]].

The [[Event engine]] reducer takes state and a validated event and returns new state plus effects. A repeated event ID leaves state unchanged and emits no effects. The contract also specifies offer revisions, interrupted playback, staff control and operation reconciliation.

## Sources

- [contracts/v2/README.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/contracts/v2/README.md)
- [contracts/v2/events.json](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/contracts/v2/events.json)
- [contracts/v2/sync.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/contracts/v2/sync.py)
- [services/api/reception/reducer.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/reception/reducer.py)
- [services/voice/engine/events.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/voice/engine/events.py)
