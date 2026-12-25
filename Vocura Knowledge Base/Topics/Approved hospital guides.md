---
title: Approved hospital guides
tags:
  - vocura/workflow
---

# Approved hospital guides

Reception answers public questions, such as visiting arrangements, from reviewed hospital material. The knowledge module has an explicit fallback when it cannot verify an answer and offers a route to staff.

Follow [[Reception API]] for the turn decision. Use [[Doctor choice and booking]] for current doctor availability, which comes from the hospital roster and schedule. Private billing and report status pass through [[Caller verification]].

## Sources

- [services/api/knowledge.py](file:///D:/Vocura%202.0/services/api/knowledge.py)
- [services/api/knowledge/hospital-guide-en.json](file:///D:/Vocura%202.0/services/api/knowledge/hospital-guide-en.json)
- [services/api/knowledge/hospital-guide-hi.json](file:///D:/Vocura%202.0/services/api/knowledge/hospital-guide-hi.json)
- [services/api/test_knowledge.py](file:///D:/Vocura%202.0/services/api/test_knowledge.py)
