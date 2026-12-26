---
title: Patient call
tags:
  - vocura/interface
---

# Patient call

The React entry point sends the home route to the patient screen. The caller chooses a language and can speak through a LiveKit room or type a message during the call.

Speech goes to the [[Voice worker]]. A typed message enters the [[Reception API]] on the same call, allowing someone to finish a turn when audio is difficult. [[Caller verification]] applies before private records or changes. For a requested transfer, follow [[Staff handoff]].

The same web entry point loads the [[Staff desk]] for staff routes.

## Sources

- [apps/web/app.tsx](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/apps/web/app.tsx)
- [apps/web/patient/Patient.tsx](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/apps/web/patient/Patient.tsx)
- [apps/web/patient/Conversation.tsx](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/apps/web/patient/Conversation.tsx)
- [docs/INTERFACE.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/INTERFACE.md)
