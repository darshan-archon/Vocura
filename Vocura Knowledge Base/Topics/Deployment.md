---
title: Deployment
tags:
  - vocura/operations
---

# Deployment

Compose runs the web client, LiveKit, [[Voice worker]], [[Reception API]], [[Hospital system]] and PostgreSQL. The database setup assigns the hospital and reception services separate logins and databases. The backup service is defined alongside the runtime services.

The isolated 2.0+S lab uses a separate Compose project, synthetic environment and disposable data. Check the lab runbook when interpreting [[Evaluation]] results. Voice settings and warm-worker counts affect what a capacity measurement means.

## Sources

- [compose.yaml](file:///D:/Vocura%202.0/compose.yaml)
- [services/db/setup.sh](file:///D:/Vocura%202.0/services/db/setup.sh)
- [services/db/backup.sh](file:///D:/Vocura%202.0/services/db/backup.sh)
- [tests/v2s/README.md](file:///D:/Vocura%202.0/tests/v2s/README.md)
- [docs/CAPACITY.md](file:///D:/Vocura%202.0/docs/CAPACITY.md)
