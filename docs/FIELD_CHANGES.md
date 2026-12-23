# Local change inventory

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Compared with the SHA-256 inventory of the working tree taken before the field pass. This includes changes to files that were already untracked at the start. Git diff alone will not reconstruct this candidate. All paths are relative to the Darshan checkout. Secrets, private manifests and generated test environments are outside this file list.

Changed 24 existing paths and added 72 including this inventory. All 770 original inventory paths remain present. No staged changes. The final working tree also contains pre-existing user work.

| Path | Compared with starting files | SHA-256 prefix |
|---|---|---|
| [.env.example](../.env.example) | Modified | 174df7c8175971bc |
| [.github/workflows/field-checks.yml](../.github/workflows/field-checks.yml) | Added | 1168ab655a4ed40d |
| [README.md](../README.md) | Modified | 17b3372cd6956681 |
| [apps/web/staff/Calls.tsx](../apps/web/staff/Calls.tsx) | Modified | 14982b053d35860d |
| [compose.stage.yaml](../compose.stage.yaml) | Added | f0af7ef1c2a63ab0 |
| [compose.yaml](../compose.yaml) | Modified | 93813c4b63f44b2c |
| [docs/EVALUATION.md](../docs/EVALUATION.md) | Modified | 3e06f7cda1aeb122 |
| [docs/FIELD_CHANGES.md](../docs/FIELD_CHANGES.md) | Added | self |
| [docs/FIELD_ENGINEERING.md](../docs/FIELD_ENGINEERING.md) | Added | c3281fd941b8c6fa |
| [docs/INTEGRATION.md](../docs/INTEGRATION.md) | Modified | 714523e451b8a7f4 |
| [ops/diagnose.py](../ops/diagnose.py) | Added | fb5840d13c349b51 |
| [ops/field_profile.py](../ops/field_profile.py) | Added | 65c215ce16d9a900 |
| [ops/hospital-tests.ps1](../ops/hospital-tests.ps1) | Added | 6776ed3eeb40bb4a |
| [ops/rtc.stage.yaml](../ops/rtc.stage.yaml) | Added | a35596f5d2c899b5 |
| [ops/stage.py](../ops/stage.py) | Added | 9d3a2a49c367f3b8 |
| [ops/test_profile.py](../ops/test_profile.py) | Added | e604ce9bb7a9b799 |
| [ops/watch_stage.py](../ops/watch_stage.py) | Added | a71e329fb5c611dc |
| [services/api/.dockerignore](../services/api/.dockerignore) | Added | 9244116e43d497a9 |
| [services/api/Dockerfile](../services/api/Dockerfile) | Modified | ed3ad32e0a3c83e6 |
| [services/api/calls.py](../services/api/calls.py) | Modified | fb20b0d214f9fdf5 |
| [services/api/contextual.py](../services/api/contextual.py) | Modified | 0d4b39aa8e566880 |
| [services/api/conversation.py](../services/api/conversation.py) | Modified | ce7395b2924f8401 |
| [services/api/dialogue_tools.py](../services/api/dialogue_tools.py) | Modified | 253c491f50e08656 |
| [services/api/hindi_replies.txt](../services/api/hindi_replies.txt) | Modified | c9ba3ed4905bb39a |
| [services/api/main.py](../services/api/main.py) | Modified | 229be0ae0133e893 |
| [services/api/model_gate.py](../services/api/model_gate.py) | Modified | 94421c42003eeb12 |
| [services/api/model_memory.py](../services/api/model_memory.py) | Modified | 156a8bb32bfeab81 |
| [services/api/read_plan.py](../services/api/read_plan.py) | Added | 3184dab2a6f705e6 |
| [services/api/reception.py](../services/api/reception.py) | Modified | b67339cd34f55abc |
| [services/api/reception_memory.py](../services/api/reception_memory.py) | Modified | 4276133a83abaa65 |
| [services/api/runtime.constraints](../services/api/runtime.constraints) | Added | bdc92b9b473ef56c |
| [services/api/runtime_trace.py](../services/api/runtime_trace.py) | Added | 14ffbb9acb416d73 |
| [services/api/spoken_reply.py](../services/api/spoken_reply.py) | Modified | 9f2feab51f223c1c |
| [services/api/test_field.py](../services/api/test_field.py) | Added | 9ea6b4c0cbd1b31c |
| [services/db/sealed.sh](../services/db/sealed.sh) | Added | cd21626b1eef56a9 |
| [services/hospital/.dockerignore](../services/hospital/.dockerignore) | Added | 9244116e43d497a9 |
| [services/hospital/Dockerfile](../services/hospital/Dockerfile) | Modified | 9cc6d7e8cd893948 |
| [services/hospital/runtime.constraints](../services/hospital/runtime.constraints) | Added | 57543a48ec36b9be |
| [services/voice/.dockerignore](../services/voice/.dockerignore) | Added | 9244116e43d497a9 |
| [services/voice/Dockerfile](../services/voice/Dockerfile) | Modified | 3db34149292db228 |
| [services/voice/check_journey.py](../services/voice/check_journey.py) | Modified | 107e5b44dabaff37 |
| [services/voice/local_speech.py](../services/voice/local_speech.py) | Modified | 9dd12dc041006903 |
| [services/voice/media_trace.py](../services/voice/media_trace.py) | Added | 85f362622616eea9 |
| [services/voice/runtime.constraints](../services/voice/runtime.constraints) | Added | ae84854249a381bd |
| [services/voice/test_media_trace.py](../services/voice/test_media_trace.py) | Added | 9ba6b9a511dc399f |
| [services/voice/worker.py](../services/voice/worker.py) | Modified | 013961d8ea4d2a86 |
| [tests/check_running_release.py](../tests/check_running_release.py) | Modified | 965890e63def5334 |
| [tests/field_eval/README.md](../tests/field_eval/README.md) | Added | c34e1d375b2296ee |
| [tests/field_eval/audit.jsonl](../tests/field_eval/audit.jsonl) | Added | a67f3b4385512c8c |
| [tests/field_eval/baseline.jsonl](../tests/field_eval/baseline.jsonl) | Added | 19bbe6d59d621d40 |
| [tests/field_eval/burst.jsonl](../tests/field_eval/burst.jsonl) | Added | 87e97d4d9a081be1 |
| [tests/field_eval/burst.py](../tests/field_eval/burst.py) | Added | ac9beee246cff8b5 |
| [tests/field_eval/candidate.jsonl](../tests/field_eval/candidate.jsonl) | Added | f4d158954349fe5a |
| [tests/field_eval/checks.json](../tests/field_eval/checks.json) | Added | 2b45170faa2325bf |
| [tests/field_eval/ctc.jsonl](../tests/field_eval/ctc.jsonl) | Added | cc39ea8941953c7b |
| [tests/field_eval/delivery.jsonl](../tests/field_eval/delivery.jsonl) | Added | 24c65518ce215c28 |
| [tests/field_eval/deploy.json](../tests/field_eval/deploy.json) | Added | ad32df8aec7ec922 |
| [tests/field_eval/export_series.py](../tests/field_eval/export_series.py) | Added | 5386e37579d66515 |
| [tests/field_eval/export_trials.py](../tests/field_eval/export_trials.py) | Added | ff86e95893e6cc8c |
| [tests/field_eval/faults.py](../tests/field_eval/faults.py) | Added | 86ac55185f2aa9f4 |
| [tests/field_eval/final-delivery.jsonl](../tests/field_eval/final-delivery.jsonl) | Added | f34d8f21e4a7ad4e |
| [tests/field_eval/final.jsonl](../tests/field_eval/final.jsonl) | Added | 59c83805cd73acc5 |
| [tests/field_eval/fresh.json](../tests/field_eval/fresh.json) | Added | 4935adf25ca9eed1 |
| [tests/field_eval/fresh.jsonl](../tests/field_eval/fresh.jsonl) | Added | cf02bcf87f70218c |
| [tests/field_eval/holdout.json](../tests/field_eval/holdout.json) | Added | 21e9cee9e4c56d9c |
| [tests/field_eval/host.json](../tests/field_eval/host.json) | Added | e22ea525aec771ac |
| [tests/field_eval/interrupt.jsonl](../tests/field_eval/interrupt.jsonl) | Added | 0633ca693383911c |
| [tests/field_eval/interrupt.py](../tests/field_eval/interrupt.py) | Added | 1c30a4ce3289dca0 |
| [tests/field_eval/linked-final.jsonl](../tests/field_eval/linked-final.jsonl) | Added | 35193d24a0614b21 |
| [tests/field_eval/linked.jsonl](../tests/field_eval/linked.jsonl) | Added | 8f890352daf462a5 |
| [tests/field_eval/mediaB.jsonl](../tests/field_eval/mediaB.jsonl) | Added | 48069a6648f346e4 |
| [tests/field_eval/observed-delivery.jsonl](../tests/field_eval/observed-delivery.jsonl) | Added | 4bb605383c2cdd58 |
| [tests/field_eval/observed.jsonl](../tests/field_eval/observed.jsonl) | Added | fe91970ce5a17190 |
| [tests/field_eval/offsets.py](../tests/field_eval/offsets.py) | Added | 10d7f84ab0cdfa6d |
| [tests/field_eval/original_pcm.jsonl](../tests/field_eval/original_pcm.jsonl) | Added | f2c0321e25ec56e4 |
| [tests/field_eval/paired.json](../tests/field_eval/paired.json) | Added | 4d01083df1cd3797 |
| [tests/field_eval/receiptsB.jsonl](../tests/field_eval/receiptsB.jsonl) | Added | 22ded096899c0739 |
| [tests/field_eval/rechecked.jsonl](../tests/field_eval/rechecked.jsonl) | Added | 2327d713fd3a6964 |
| [tests/field_eval/refused-final.jsonl](../tests/field_eval/refused-final.jsonl) | Added | 8c8276df5fa08844 |
| [tests/field_eval/repair-delivery.jsonl](../tests/field_eval/repair-delivery.jsonl) | Added | 1e290872ff7aa79a |
| [tests/field_eval/repair.jsonl](../tests/field_eval/repair.jsonl) | Added | f3e3c14a632faeab |
| [tests/field_eval/replay.jsonl](../tests/field_eval/replay.jsonl) | Added | b197d48323babbf9 |
| [tests/field_eval/replay.ps1](../tests/field_eval/replay.ps1) | Added | d73228b6177818f1 |
| [tests/field_eval/rollback-data.jsonl](../tests/field_eval/rollback-data.jsonl) | Added | 22ded096899c0739 |
| [tests/field_eval/rollforward-data.jsonl](../tests/field_eval/rollforward-data.jsonl) | Added | 22ded096899c0739 |
| [tests/field_eval/room_trials.py](../tests/field_eval/room_trials.py) | Added | 1a2c332a8b3564e9 |
| [tests/field_eval/rtc.jsonl](../tests/field_eval/rtc.jsonl) | Added | 8b49880e8435481b |
| [tests/field_eval/series-receipts.jsonl](../tests/field_eval/series-receipts.jsonl) | Added | 12adc780f154f5b4 |
| [tests/field_eval/series.jsonl](../tests/field_eval/series.jsonl) | Added | cea3d3ed8f1eb351 |
| [tests/field_eval/slow-final.jsonl](../tests/field_eval/slow-final.jsonl) | Added | 73089ad01a8c4d28 |
| [tests/field_eval/stage-stats.jsonl](../tests/field_eval/stage-stats.jsonl) | Added | f80a188fe1474fb0 |
| [tests/field_eval/stage_media.py](../tests/field_eval/stage_media.py) | Added | 1c7f9dc71ea5bb18 |
| [tests/field_eval/stage_receipts.py](../tests/field_eval/stage_receipts.py) | Added | 6d9f8db517b2cffd |
| [tests/field_eval/stage_series.ps1](../tests/field_eval/stage_series.ps1) | Added | 55bbb7c780b46c05 |
| [tests/field_eval/summarize.py](../tests/field_eval/summarize.py) | Added | 1dae907414bbf9a0 |
| [tests/field_eval/unseen.jsonl](../tests/field_eval/unseen.jsonl) | Added | 19ca0a5e30fb91cd |
