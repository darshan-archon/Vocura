---
title: Start here
tags:
  - vocura/guide
---

# Start here

Vocura is an English and Hindi voice receptionist for a synthetic hospital outpatient desk. Follow a question from the caller’s microphone to the code that decides what reception can say or change.

Open [[Reception map.canvas|Reception map]] for the visual overview. In Obsidian’s Graph view, select any topic to follow its links and backlinks.

## Open this vault on another computer

In Obsidian, choose **Open folder as vault** and select the `Vocura Knowledge Base` folder inside your clone. Notes, Graph view and the canvas work offline. Source links open the documented revision on GitHub and require network access and repository permissions. For local edits, open the path shown on the link from the repository root.

The optional Windows push receiver is separate. An existing installation needs to be reinstalled from `tools/vault-sync` after relocating the clone or updating the receiver scripts. It targets one clone per Windows account and can update the notes in that clone. Reading the vault requires no receiver, tunnel or webhook.

## Follow a call

- **Where does a spoken answer come from?** Start at [[Patient call]], follow the audio to [[Voice worker]], then follow the transcript to [[Reception API]]. [[Approved hospital guides]] explains where answers about the hospital come from.
- **When does an appointment become real?** Start at [[Doctor choice and booking]]. Follow the offer through [[Caller verification]] to the write in [[Hospital system]].
- **Who has the microphone after escalation?** Follow [[Staff handoff]] into [[Staff desk]]. The request, its acceptance and the live audio connection are separate events.

## Explore the repository

[[Event engine]] and [[Event contract]] describe the newer call path. [[Deployment]] identifies the processes and databases. [[Evaluation]] explains what each test observes. [[Rebuild roadmap]] connects proposals to milestone evidence. [[Graph sources]] records which relationships came from Graphify and which files confirm them.

## Sources

- [README.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/README.md)
- [docs/ARCHITECTURE.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/ARCHITECTURE.md)
