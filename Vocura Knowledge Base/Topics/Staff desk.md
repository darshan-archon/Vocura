---
title: Staff desk
tags:
  - vocura/interface
---

# Staff desk

The web app maps `/staff` to the desk, `/wall` to a shared display and `/engineering` to timing. Staff can inspect active calls, follow the timeline and act on handoff requests.

An authenticated event stream from the [[Reception API]] updates the console. [[Staff handoff]] explains how acceptance and microphone connection are tracked. The hospital’s own front-office screens are described in [[Hospital system]].

## Sources

- [apps/web/app.tsx](file:///D:/Vocura%202.0/apps/web/app.tsx)
- [apps/web/staff/Console.tsx](file:///D:/Vocura%202.0/apps/web/staff/Console.tsx)
- [apps/web/staff/HandoffCard.tsx](file:///D:/Vocura%202.0/apps/web/staff/HandoffCard.tsx)
- [services/api/staff_stream.py](file:///D:/Vocura%202.0/services/api/staff_stream.py)
- [docs/DESK_AND_VOICE.md](file:///D:/Vocura%202.0/docs/DESK_AND_VOICE.md)
