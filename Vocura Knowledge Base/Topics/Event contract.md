---
title: Event contract
tags:
  - vocura/contract
---

# Event contract

The canonical event definitions live in `contracts/v2`. The sync script copies them to the API reception package and voice engine package. The schema restricts cross-service event fields. Partial transcripts and raw speech boundaries stay inside the [[Voice worker]].

The [[Event engine]] reducer takes state and a validated event and returns new state plus effects. A repeated event ID leaves state unchanged and emits no effects. The contract also specifies offer revisions, interrupted playback, staff control and operation reconciliation.

## Sources

- [contracts/v2/README.md](file:///D:/Vocura%202.0/contracts/v2/README.md)
- [contracts/v2/events.json](file:///D:/Vocura%202.0/contracts/v2/events.json)
- [contracts/v2/sync.py](file:///D:/Vocura%202.0/contracts/v2/sync.py)
- [services/api/reception/reducer.py](file:///D:/Vocura%202.0/services/api/reception/reducer.py)
- [services/voice/engine/events.py](file:///D:/Vocura%202.0/services/voice/engine/events.py)
