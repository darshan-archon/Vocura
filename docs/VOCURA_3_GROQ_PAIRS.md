# Groq demo follow-up on combined

The API can answer two related public requests in one dispatch. Each part must match an active, reviewed hospital source. The provider sees a structured brief with the previous subject, language style, conversation move, requested focus and verified phrases. It writes the connecting language and can refer to the same subject with a pronoun. The backend checks both parts before delivery. Missing or rejected parts fall back together. Topic corrections can carry over both hours and directions. The call history and receipt gate still excludes private sessions, stale turns and interrupted playback.

The public path now covers 11 attributes including drinking water and toilets, eye clinic desk hours and general medicine desk hours. It permits up to 12 eligible turns. Ambiguous, unsupported and workflow conversations still depend on the local controller. Code-switched input often receives Hindi. This is limited public dialogue, with structured interpretation and restricted generation. It cannot answer arbitrary patient questions or perform record operations through Groq.

## Reproduction

Use the existing lab with Docker, Python and local Ollama qwen2.5:3b. Use a new filename for every run. This example sends nothing to Groq.

```powershell
$env:V3_REPLAY_DIALOGUE='pairs'
python -B -X utf8 tests/evidence/decision_provider.py tests/evidence/repeat_offline.jsonl --dialogue
python -B -X utf8 tests/evidence/check_public_pairs.py tests/evidence/repeat_offline.jsonl
```

[Original inputs](../tests/evidence/dialogue_pairs.json) · [First attempt](../tests/evidence/public_pairs3.jsonl) · [After direction fix](../tests/evidence/public_pairs4.jsonl) · [Separate allowance](../tests/evidence/public_pairs5.jsonl) · [Final hosted trial](../tests/evidence/public_pairs6.jsonl) · [Offline replay](../tests/evidence/public_pairs_offline.jsonl)

Each hosted trial has nine live rows. Its initial outage rows use a different guided set. Use the dedicated offline file for matching questions. Earlier public_pairs1 and public_pairs2 files used a different development set and revealed lost carryover and Hindi agreement problems.

| Synthetic API trial | Expected facts present | Groq authored | Invalid | Median ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| First attempt | 7/9 | 2 | 2 | 2279 | 5536 |
| Indirect directions and timing | 9/9 | 3 | 2 | 2683 | 6612 |
| Separate terminal hosted allowance after three local safety reads | 9/9 | 5 | 3 | 1860 | 3103 |
| Simpler Hindi instructions | 9/9 | 8 | 0 | 1910 | 2871 |

The last Hinglish canteen question used a local guide after four local calls. The fourth safety read remains terminal. Trial timings varied with machine load. This sample cannot establish a latency improvement. The checker looks for qualifiers, handoff and urgent flags. The same nine synthetic text inputs were reused during development. These are API measurements using simulated playback, without microphone, speech recognition, synthesis, delivery or real patient evaluation.

## Local demo

[Compose override](../compose.groq-demo.yaml) was validated with a placeholder using Docker Compose config --quiet. It is separate from the running desktop stack. Only use it with synthetic traffic. For a dedicated demo project, load GROQ_API_KEY into the invoking environment privately and include -f compose.groq-demo.yaml after the base and local override files. Only the API receives this variable. Avoid printing rendered config. The demo uses openai/gpt-oss-20b, a maximum of 32 requests, 8 per minute, two simultaneous requests and a shared reservation ceiling of USD 0.016. Existing ledger limits survive restart. A conflicting or disabled policy will fall back. To revert, omit the override when recreating the API. Do not reset the ledger.

The matched outage and mock runs each retained expected facts on all nine turns. The final provider group passed 71 tests per engine. Earlier in the pass, contract 94, dialogue 199 and repairs 150 passed per setting. The groups overlap. Only the provider suite was repeated after the final allowance and prompt updates.
