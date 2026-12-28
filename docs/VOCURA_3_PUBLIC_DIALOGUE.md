# Groq public conversation trial

Local changes on combined, base c987c615. No deployment. The existing API provider configuration and selective policy are required. Set VOCURA_GROQ_DIALOGUE=1 in the isolated API process to opt in. Unset it or set it to 0 and recreate that process to restore prior behavior. See [provider controls](VOCURA_3_ACTIVATION_AND_ROLLBACK.md). Do not put keys in trial output.

## Where dialogue is generated

The locked controller in services/api/control/decision.py resolves a single public topic using public_dialogue.project. The provider receives a bounded description of the conversation move, earlier topic, requested attribute, language style and two approved fact phrases. Groq writes the connecting language as a spoken sentence. No raw conversation, caller identifiers or tool access go to Groq through this path. The backend still decides what question was asked. This is real but limited surface generation.

Supported facts cover pharmacy and canteen hours and locations, parking, lifts, consultation charges and payment methods. Only the first six turns of a qualifying public-only session are eligible. Private, clinical, mixed and unsupported turns stay with local handling. The public chain requires the previous playback receipt and screened history. Admission and dispatch recheck the session, source version and turn before reuse. No schema migration. Authorization, safety and booking stay local. A safety-only budget slot lets screening finish under restricted conditions and cannot fund another hosted answer.

restricted_groq.py and public_dialogue.render enforce form, approved spans, limited connecting vocabulary and topic checks. These checks can reject valid paraphrases and cannot prove fluent grammar. Source fallback remains available on timeout, outage, budget denial or invalid output. A request to repeat can replay the delivered fact locally. A fully understood public question challenging the need for staff gets a local explanation. Explicit requests and emergencies retain priority.

## Evidence

Synthetic patient turns through /internal/turn using TestClient, isolated Docker database and local Ollama relay. Playback receipts simulated. No microphone, recognition, TTS, LiveKit transport, human raters or concurrent voice load. Each file combines separate arms. Compare only live rows across hosted runs.

| Run | Hosted sentences accepted / attempted | Observations |
| --- | --- | --- |
| [Guided](../tests/evidence/dialogue_live1.jsonl) | 4/7 | Duplicate articles and Hindi postpositions survived early placeholder checks. Switched to literal spans and tightened rendering. |
| [Fresh interactive](../tests/evidence/dialogue_fresh.jsonl) | 1/3 | Three improvised calls of three turns each, written one turn at a time by the coding agent. Missed Hindi floor reference, Hinglish correction, and an unnecessary transfer. The outage arm used earlier inputs. |
| [Same inputs after fixes](../tests/evidence/dialogue_corrected.jsonl) | 6/6 | Six generated answers in nine turns, one local hours answer, one local repeat and one unnecessary transfer. Median API time across nine turns was 1,843 ms. 1,753 hosted tokens. |
| [Final offline](../tests/evidence/dialogue_final_offline.jsonl) | Simulated only | After fixing the transfer question, no handoff across nine mock and nine outage turns. One invalid mock response fell back to the source. |

The live replies included “The pharmacy is on the ground floor beside the billing counter.” and “फार्मेसी भूतल पर बिलिंग काउंटर के पास है।” The Hinglish correction changed the subject from lifts to the canteen and received “कैंटीन ब्लॉक सी के भूतल पर है।” Romanized input often got Hindi output. In the final offline replay the staff objection received “I can answer that without transferring you. The canteen opens at 7 a.m. and closes at 9 p.m.”

The second live pass reused known questions. Acceptance measures validator success only. The final staff fix has no new hosted trial. The initial empty dry and live files represent harness setup failures before completed trials. Total known estimated cost for the three completed live trials was USD 0.00085496 excluding three early rejected responses with missing usage.

## Reproduction

Run from the repository root with Docker lab prerequisites and the existing local Ollama model. Use a new output filename. The following commands use no live Groq credentials.

```powershell
foreach ($suite in 'provider','contract','dialogue','repairs') { python -B -X utf8 tests/v3_lab.py $suite }
$env:V3_REPLAY_DIALOGUE='1'
python -B -X utf8 tests/evidence/decision_provider.py tests/evidence/dialogue_repeat_local.jsonl --dialogue
```

Each engine setting passed provider 65, contract 94, dialogue 199 and repairs 150. Groups overlap. The provider suite includes rejection, interruption, transfer and emergency regressions. For a separately authorized fresh hosted trial use a clean shell with the provider trial safeguards, omit the replay variable and add --live --interactive. Preserve failures and use new callers before drawing conclusions about generalization.
