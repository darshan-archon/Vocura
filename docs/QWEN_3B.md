# Qwen2.5 3B evaluation

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

This comparison adds qwen2.5:3b to the server-wide selector at f05773c. Previously the 3B tag could only override the conversation planner. The same selection now applies to intent screening, public guide selection, dialogue and the model cache namespace. The server still validates questions, enforces verification and controls all writes. A model topic is never permission to perform an operation.

## Switching a local test instance

Leave VOCURA_DIALOGUE_MODEL empty. With an updated image and no open calls, set VOCURA_MODEL=qwen2.5:3b in the ignored Compose environment and run `docker compose up -d --no-deps --force-recreate api`. Check `docker compose exec api python -c "import model_gate,dialogue_tools;print(model_gate.model(),dialogue_tools.model())"`. Both tags should match. Restore qwen3.5:4b the same way. The previous 9B option is still supported.

## Paired baseline

Windows host, Docker, Ollama CPU, 4096 context, local offline voice worker and isolated synthetic records. Sequential arms, 3B first. The smaller model is 357c53fb659c and the control is d8b0f5e9760c. See [exact requests and results](QWEN_3B_RESULTS.json). Keys 3 and 4 identify arms. Request index equals case index. Reinsert the model tag before replay. No 9B run here.

| Metric | Qwen2.5 3B | Qwen3.5 4B |
| --- | ---: | ---: |
| Ollama resident size | 2.2 GB | 3.1 GB |
| Cold first token / finish, ms | 5162 / 5676 | 7666 / 8399 |
| Warm first token median / p95, ms | 331 / 1136 | 3732 / 4515 |
| Warm finish median / p95, ms | 966 / 2994 | 3934 / 5316 |
| Warm median generated tokens/s | 11.51 | 8 |
| Exact prompt checks | 18/24 | 15/24 |

Run tests/compare_ollama.py inside the isolated API with the chosen tag unloaded first. Eight real request builders run three times with streaming for measurement. The first request is cold. The other 23 include prompt reuse. p95 is nearest rank. The application normally waits for the whole structured answer. Both models passed the four intent cases and one guide choice all three times. Both missed the indirect refusal and added directions to a Hinglish parking topic. 3B selected only documents for the Hindi paperwork question. 4B added arrival too. These are strict topic matches on repeated prompts, too few for language or safety rankings. The actual refusal bypasses these suggestions.

Use tests/compare_reception.py followed by --followup against a fresh isolated server with the fake hospital. The first 34 and next 14 turns include direct answers that bypass generation. The harness checks for unintended bookings. It does not score every reply. For voice, run tests/observe_turns.py alongside tests/browser/compare_voice.py. Each of three fresh calls plays the same two synthetic English turns. The observer polls the database, so commit time is approximate. First audio measures onset after input ends, not verified comprehension.

## Application observations before the conversation fixes

| Model | 34-turn median / p95, ms | Turns reporting dispatch across 48 | Median for those turns, ms | First audio for clarification, ms | Recovery |
| --- | ---: | ---: | ---: | --- | --- |
| 3B | 47.0 / 3789 | 12 | 996.0 | 5563, 4745, 5206 | invalid, invalid, invalid |
| 4B | 72.0 / 6180 | 13 | 5317 | 13973, 8524 | unavailable, None |

All three 3B calls reached the expected audio patterns, but all three clarification attempts fell back after validation. Two of three 4B calls reached both patterns. Trial 1 failed an assertion before the first timed response. Cause unknown. The mixed English/Hindi fee question got a fee amount from 3B and a clarifying question from 4B. Both routed the two explicit breathing warnings urgently and two direct requests for staff routinely. No unintended bookings were observed. The application asked for a phone number on 3B after an unavailable doctor choice. 4B lost the booking reference too. The guide missed a plain parking query on 3B after a refusal. 4B answered that question but missed the subsequent department request in a separate refusal scenario.

Do not attribute the full difference in voice delay to the models. Ollama reported 3B resident alongside 4B during part of the application run. The host was shared. Memory and CPU in the JSON are machine-wide samples during model residency. Dispatch includes different paths. Audio includes recognition, endpointing and speech synthesis. These are observations from a development machine, not estimates of service capacity.

## Repairs and 3B recheck

The synthetic caller requested an appointment and then said “I'm not sure where to start.” In a separate instrumented reproduction, the model asked “What part of the booking process would you like explained?” The validator knew “explain” but rejected “explained”. The validator now accepts that inflection. Negative tests still exclude requests for names, phone numbers, private details and a premature booking time. The three voice replays after the change had no validation recovery. First audio on the second turn took 4513, 4600 and 4546 ms. This is still slow. With only three repeats and variable host load, timing changes cannot be attributed to the code change alone.

An 11-turn isolated API replay on 3B verified a missing second choice across Hindi and English, “Book that” without identity collection, stopping the enquiry, parking after declining verification, and the generated clarification. See recheck_3b. The voice recheck preceded the final public stop wording fix. The API replay includes it. The parking lookup uses the approved guide and unavailable ordinals now leave an explicit unresolved selection. No new database columns or patient data are needed.

The final 82 targeted integration and regression checks passed separately under each model configuration. These include mocked model responses, independent of the actual Ollama calls above. Keep 4B as the current default while trialling 3B for speed. More varied bilingual voice turns and a clean, load-controlled comparison are needed before changing the default.
