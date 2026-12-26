# VOCURA 2.0+S | Monday demo plan

**Final day · Monday, 28 December 2026. Freeze Sunday evening.**  
Team handoff for Claude Code and the builders. Proposed work as of 25 December, based on `5b6c27b`. Read [project state](STATE.md) and [M6 evidence](evidence/M6.md) first. This brief stands alone if the local conversation draft is missing.

## What the judges should hear

> “I need an eye appointment for my mother after five on Friday. Is parking free?”  
> While VOCURA offers a time, interrupt with “Actually, Monday. Hindi mein bataiye.”

Keep the mother, department and time preference. Answer parking from approved hospital information or offer to check with staff. Discard Friday’s offer, switch to Hindi and check Monday. If no matching slot exists, ask before relaxing a preference. Verify identity and proxy permission, read back the exact slot and require explicit confirmation. A retry must leave exactly one appointment. Then ask for a person. Show the correct staff card, two-way audio, AI silence during takeover and a clean hang-up. Use fictional people throughout.

## Three workstreams, one build

| When | Prashanth · backend and integration | Conversation developer | Voice and dashboard developer |
|---|---|---|---|
| Fri 25 | Save the working local configuration. Add a provider interface and simulated quota responses. | Record current failures. Pass relevant memory into the planner. | Rehearse the local call and instrument time to first useful speech. |
| Sat 26 | Wire one optional Groq adapter and a shared quota tracker. Test offline failures first. | Handle corrections and side questions together. Validate facts and improve one reply at a time. | Stop stale speech on interruption. Check staff acceptance, two-way audio, handback and alert cleanup. |
| Sun 27 | Integrate, compare modes and freeze the best verified configuration. | Review Hindi and Hinglish with bilingual listeners. Retest unseen cases. | Run three consecutive rehearsals on two devices, including a network failure. Save a local backup recording. |
| Mon 28 | Warm the selected model, check service health and rehearse once. | Use the frozen demo script and verified results. | Check microphones, headphones, dashboard and backup recording. |

Ask the business teammate to write 10 fresh scenarios independently on Friday. Keep them hidden until Sunday. This is a demo check, not a replacement for the planned independent evaluation.

## Claude Code implementation brief

1. **Protect the baseline.** Keep LiveKit, the existing hospital backend and PostgreSQL. Keep `V2S_ENGINE=legacy` as the default. Test event mode separately. The prior unseen comparison was 29/40 for event versus 30/40 for legacy. Do not promote based on practice scores. Leave original VOCURA untouched.
2. **Use memory selectively.** In `services/api/reception/`, connect `context_builder.py` to `planner.py`. Include the active patient relationship, pending task, latest preferences, rejected choices and unresolved question. Have the planner return structured changes and side questions. The backend checks each change and invalidates outdated offers. Never infer consent from “mm-hmm”.
3. **Route once per turn.** Extend `services/api/model_gate.py` behind a provider adapter. Keep safety first and existing urgency protections active. Separate routine staff requests from urgent alerts in shadow tests. Handle repeats and explicit confirmations in backend state. Use local Qwen for simple language. Route complex corrections directly to an eligible hosted model only when enabled. Compare providers on identical inputs offline. Never let two models execute actions.
4. **Make quota handling predictable.** Start with Groq GPT-OSS 120B, then benchmark GPT-OSS 20B and Qwen 27B before allowing fallback. Check [actual limits](https://console.groq.com/settings/limits). Never assume 300 daily requests. Track requests and tokens per minute and day across workers, respecting shared limits. Reserve before sending, reconcile response headers, honor retry-after on HTTP 429 and skip exhausted models. Allow at most one approved alternate within the turn deadline. On timeout or invalid output, use a safe local reply, clarification or staff. Ignore late replies after corrections or takeover.
5. **Speak naturally.** Use short acknowledgments and one focused follow-up. Keep permission, urgent guidance and booking confirmations fixed. Allow paraphrases only after checking every fact against backend results. Keep phrase playback. Test Smart Turn as an optional CPU observer only if time remains. Never delay urgent escalation. Preserve digit pauses.

## Sunday release decision

- Compare matched synthetic English, Hindi and Hinglish turns under equal load. Record correct outcomes, lost preferences, false alerts, missed urgency, first useful audio median and p95, interruption delay, cloud requests and fallback reason. Aim for under 3 seconds median and 250 ms p95 to stop speaking. Exclude filler from timing.
- Simulate exhausted quota, malformed output, no internet, a dropped booking response and staff disconnect. Block any candidate that invents facts, misses an urgent test, duplicates a booking, leaks private details or speaks over staff. If the new path fails, use the last verified local flow and disclose its limits.
- Outside inference needs owner approval and a spending cap. Default to zero spend, cloud off, synthetic fixtures and server-side secrets. Never send patient identifiers, raw call recordings or credentials. No public deployment, framework migration, new database or hardware purchase this weekend.

**Handoff back to Prashanth** — report changed files, measured results, failures, chosen settings and rollback steps. This planning handoff alone does not authorize implementation, spending, commits or pushes.
