---
title: Hospital system
tags:
  - vocura/service
---

# Hospital system

The synthetic hospital has its own front-office screens, REST API and PostgreSQL database. In connected mode it owns the patient roster, doctors, open slots and appointments. Staff working directly in the hospital can change the same schedule callers hear.

Vocura’s connector follows the hospital change feed to refresh its working copy. For [[Doctor choice and booking]], it submits the confirmed write to the hospital before committing the reception copy. With the connector disabled by configuration, the standalone demo uses local clinic data. [[Deployment]] describes the database boundary.

## Sources

- [services/hospital/app.py](file:///D:/Vocura%202.0/services/hospital/app.py)
- [services/hospital/views.py](file:///D:/Vocura%202.0/services/hospital/views.py)
- [services/hospital/schema.sql](file:///D:/Vocura%202.0/services/hospital/schema.sql)
- [services/api/hospital_link.py](file:///D:/Vocura%202.0/services/api/hospital_link.py)
- [docs/HOSPITAL_SYSTEM.md](file:///D:/Vocura%202.0/docs/HOSPITAL_SYSTEM.md)
