---
title: Graph sources
tags:
  - vocura/guide
---

# Graph sources

Graphify identifies the connected repository as `darshan-archon/Vocura`. Its promoted index at `52cf04ff68f075291f441971248303426db705bc` reports 1,365 nodes and 3,013 edges. The local checkout used for this vault is `5b6c27b6d2acd0c5362fe35a5649f3427ef84184`. Those totals describe the remote index.

## Relationships checked in both snapshots

- The [[Web entry point]] loads the [[Patient screen module]] and [[Staff console module]].
- The [[Worker entry point]] imports the [[Room role helper]], [[Turn delivery helper]], [[Provider checks]] and [[Local speech module]]. [[Takeover media tests]] imports the worker.
- [[Takeover API tests]] exercises handoff acceptance in the [[API entry point]].

Graphify returned these file neighbors. Their imports or route references were checked in the local source. The [[Turn delivery helper]] also visibly posts to the local API’s internal turn route.

## Local coverage

The index did not resolve the local paths for the hospital app, conversation module or reception orchestrator. The [[Hospital system]], [[Reception API]] and [[Event engine]] notes cite the checkout for these areas. The topic graph covers selected architecture, workflows, tests, documents and roadmap milestones. Local environment values, backups and runtime outputs are outside its scope.
