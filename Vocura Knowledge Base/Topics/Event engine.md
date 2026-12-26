---
title: Event engine
tags:
  - vocura/service
---

# Event engine

Vocura can pin a call to legacy, shadow or event processing. Legacy is the documented default. Shadow mode observes committed legacy outcomes. Event mode records the turn and its events in the same transaction.

The [[Event contract]] defines the inputs to the reducer and the effects it can return. The tool gateway reads hospital facts for a proposal. Before an existing writer commits a confirmed action, the caller of that writer must revalidate the proposal. This connects event planning to [[Doctor choice and booking]].

Read [[Rebuild roadmap]] for implementation status and [[Evaluation]] for comparisons across engines.

## Sources

- [services/api/reception/orchestrator.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/reception/orchestrator.py)
- [services/api/reception/reducer.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/reception/reducer.py)
- [services/api/reception/tool_gateway.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/reception/tool_gateway.py)
- [docs/v2s/STATE.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/v2s/STATE.md)
