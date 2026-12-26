---
title: Deployment
tags:
  - vocura/operations
---

# Deployment

Compose runs the web client, LiveKit, [[Voice worker]], [[Reception API]], [[Hospital system]] and PostgreSQL. The database setup assigns the hospital and reception services separate logins and databases. The backup service is defined alongside the runtime services.

The isolated 2.0+S lab uses a separate Compose project, synthetic environment and disposable data. Check the lab runbook when interpreting [[Evaluation]] results. Voice settings and warm-worker counts affect what a capacity measurement means.

## Sources

- [compose.yaml](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/compose.yaml)
- [services/db/setup.sh](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/db/setup.sh)
- [services/db/backup.sh](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/db/backup.sh)
- [tests/v2s/README.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/tests/v2s/README.md)
- [docs/CAPACITY.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/CAPACITY.md)
