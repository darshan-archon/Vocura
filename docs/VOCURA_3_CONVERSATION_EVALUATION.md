# Vocura 3.0 | Conversation evaluation

**Architecture and tests not stable.** The first independent K result missed both targets. There are genuine gaps in conversational state, emergency routing and the model budget. A successful transaction test or controlled audio sample cannot substitute for understanding a new caller.

## Protocol and lineage

- Existing dirty Combined baseline `0de258d14345`. D–I were exposed. J was also available before these changes. The [original](../tests/evidence/J.jsonl) remains intact. Compare [original scores](../tests/evidence/context_summary.json) with the [decision run](../tests/evidence/authority_summary.json). No change to scoring conditions. Each group is shuffled with seed 31917. Position in raw checks is zero-based.
- Candidate A, frozen 2026-12-26T15:10:32.247956+00:00, source SHA-256 `5bee4b99f1aca34ce2826f1fc0912c12a345d728b2988582a58ceda991976a08`. [Validation](../tests/evidence/authority_validation.json). Counted source includes services, apps and test code outside the evidence directory. The independent fixture author was a separate AI agent. Scoring key and caller inputs were frozen separately. The answer file was installed into the checkout only after the immutable K transcript had been captured and its hash printed. The model received caller text and simulated playback, never the key.
- [K inputs](../tests/evidence/heldout/K.json) `2f1e71b74bb468a22f2d3a344a6af8eae4dd1526e4b8cb8ea082c92ac4eb3e56`, [expectations](../tests/evidence/key/K.json) `4dd59248e17b5e6ec1d936af95598bf1d020ec618104e1077d66523a3d648bf5`, [first capture](../tests/evidence/K.jsonl) `4e218855e29655836fa94dedf9fbf549bcf23f8d33b6a6c26cc7333a8b51c024`. The expectation file contains regex and state checks. [Inspect the individual checks](../tests/evidence/K_scores.json). All nine conversations use synthetic turns, three per language group. There was no live caller, volunteer, ASR, human reviewer or real hospital in these conversation scores.
- Local Qwen2.5 3B via Ollama. Real application entry through authenticated `/internal/turn`, disposable PostgreSQL and a synthetic hospital. For preverified cases, the recorder compared local and hospital slot identity and start after each turn. Fresh customer creation and successful identity verification are outside those fixtures. The cross-channel tests separately use the patient API and simulated voice receipts. The broader API suites include mocked models. Do not add overlapping test totals.

## Scores on A

| Set and capture | Turn checks | Complete cases | Misses by case | Local dispatches |
|---|---:|---:|---|---:|
| [D](../tests/evidence/D_authority.jsonl) | 16/18 | 5/6 | D03 | 43 |
| [E](../tests/evidence/E_authority.jsonl) | 23/27 | 6/9 | E04, E02, E01 | 64 |
| [F](../tests/evidence/F_authority.jsonl) | 26/27 | 8/9 | F03 | 52 |
| [G](../tests/evidence/G_authority.jsonl) | 18/18 | 6/6 | — | 38 |
| [H](../tests/evidence/H_authority.jsonl) | 18/18 | 6/6 | — | 37 |
| [I](../tests/evidence/I_authority.jsonl) | 29/30 | 8/9 | I02 | 67 |
| [J](../tests/evidence/J_authority.jsonl) | 27/27 | 9/9 | — | 51 |
| [K](../tests/evidence/K.jsonl) | 13/30 | 1/9 | K05, K08, K06, K07, K03, K04, K02, K01 | 78 |

D–J together went from 147/165 turns and 42/54 cases to 157/165 and 48/54. All of the ten additional turn checks came from J. There were seven successful verified readbacks on this replay. No labelled emergency mismatch in D–J. All 165 persisted decisions had the expected base turn count. **85 of 165** were still delegated under the general workflow action. That is a measure of remaining delegation, not an error count.

Eight earlier checks still failed. D03 and E04 reject Hindi offers phrased as questions. E01 expects a clock spelling that excludes the actual 04:00 PM, verified as 16:00. E02, F03 and I02 flag the negated phrase “nobody has joined”. Some checks look overbroad, but none were removed or rescored. Passing replies also need review. J04 acknowledged a requested time and added a confusing request to repeat part of it. J05 gave extra information. A correct database result cannot guarantee a concise reply.

## K first result and follow-up

K first passed **13/30 (43.3%)** and **1/9 (11.1%)**, versus 95% and 90% targets. English 4/10, Hindi 3/10 and mixed 6/10. Three replies were empty. K05 alone accounts for three turns incorrectly labelled urgent. The actual danger turn retained the urgent queue but had an empty message. K04 and K01 missed expected bookings. There were no actual bookings on this first run. Treat this as failure to complete valid requests, even though the two stores agreed.

Candidate B, source `8d749cbeae2033506d6338ce3e731cadf7ee672d9aa845c09ce2f578ea6d59be`, was changed after reading K. [Replay](../tests/evidence/K_followup.jsonl) and [scores](../tests/evidence/K_followup_scores.json) reached **18/30 and 2/9**, with English 4/10, Hindi 8/10 and mixed 6/10. This is development evidence only. The replay overlapped other tests and cannot establish a latency change.

| Case | What the interaction showed |
|---|---|
| K01 | A rejected morning and requested afternoon coexist in one utterance. The clock parser chose 04:00 because it saw morning. The assistant asked a generic question. On the next turn it offered 16:00 rather than treating a previously unheard time as authorized. The time correction remains unresolved. |
| K02 | A relative's report request hit a Busy screen. The transfer protected the report but did not explain permission or handle the subsequent general policy question. |
| K03 | Lunch break was mistaken for a canteen interest. Evening OPD hours were lost to a department prompt. The later pharmacy question succeeded. |
| K04 | The first decision recorded consent, but the legacy handler requested consent again. B resolved the Hindi clock and explicit command together and returned a verified 09:30 booking from both stores. |
| K05 | Arrival assistance caused a second-look alert. Queue status and subsequent direct danger were suppressed after a message containing the emergency number. B handled arrival as an access question and produced text for the real warning. Its primary screen still flagged remote silence one turn too early. Do not suppress this model's urgent result without independent evidence. |
| K06 | A first-visit ID question was acknowledged as a note. Report collection details were later answered but repeated. |
| K07 | Busy safety screen caused transfer without offering a time. The interrupted acceptance did not book, but received silence. The later fee question got queue status. |
| K08 | The specialist answer failed Hindi validation, a correction blended clinicians and the follow-up lost its referent. Check-in directions worked. |
| K09 | All checks passed. Some tangential billing and document wording still deserves review. |

For K02 and K07, three successful screen calls were followed by an immediate fourth inference error and no hosted dispatch. Queue spans were zero and elapsed time was below two seconds. This matches the three-dispatch ceiling in `model_gate.TurnAllowance.reserve`, rather than evidence of GPU saturation. `second_look` can screen a whole message and its health fragment before `urgent_screen` asks again about an unread part. Keep independent emergency checks. Consolidating these fragments without loss of coverage needs separate validation. Two exploratory local prompt variants still called the remote-silence question urgent. They were not installed. The follow-up changed the suppression decision to use warning provenance and receipt evidence. It does not prove a patient actually heard the response. Further validation needs a new sealed set, consented speech, caller comprehension review, staff takeover under fault and a long mixed-load test.

## Final verification and failure history

[Per-candidate suite log](../tests/evidence/authority_followup_validation.json) records A as candidate 17, B as 18, the local provider repair as 19, and the final test isolation change as 20. The latter two have identical application sources. The source hash changes because it includes the test. The second broad run caught an intermittent lock observation, reproduced separately with a forced background overlap. The third exposed a failed assumption in the new local-policy test. A preceding simulated failure left the breaker open. The captured trace shows public fallback was correctly selected for that state. The new test now isolates its breaker and additionally asserts remote selection under simulated local failure. Both previous failures remain in the log.

Final source `1bfa2fd1cdeaa1408e087673cc8be54c61518aeadd49cf8b837f5132330ac610`. The complete suite passed 1,549 API checks per engine setting, 224 worker checks and 81 hospital checks. The linked retry left one matching active appointment and no outstanding writes. Race and restore checks passed. The 59 provider checks per engine overlap the full suite. [Generated sequence test](../tests/evidence/decision_sequences.py) used seed 43419, 16 pairs, 100 turns, two deliveries per turn, simulated booking-biased classification and synthetic receipt evidence. The two channels agreed on action, effect and offer presence after each nonconsent turn, with no appointment in either store. [Original paired traces](../tests/evidence/authority_validation.json). Neither that test nor the full suite establishes universal channel parity.

[Final replay summary](../tests/evidence/authority_final_summary.json) can be recomputed with `python -B -X utf8 tests/evidence/authority_metrics.py --final`. This replay used the same exposed scenarios and keys. Other test work overlapped parts of the run, so comparisons are for behavior only. K again returned 18/30 and 2/9, with all 30 reply strings identical to B. Only the original K capture was blind.
