# Conversation and protected tasks in Vocura 2.0

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

For the latest model comparison, safety cache changes and voice measurements, see [the paired retest](../tests/qwen_retest/REPORT.md).

See the [current memory and dialogue implementation](RECEPTION_MEMORY.md) for changes to context, wording validation and voice delivery since this earlier pass.

The linked hospital now keeps the patient's task and the subject of the conversation separate. A patient who is halfway through giving a mobile number can ask about a visit, ask for the second part again or stop sharing. A booking still needs the existing checks and confirmation. All examples use synthetic records and demonstration guide content.

## Who controls a turn

1. The voice worker or typed channel sends a turn ID and the patient's words to the API. Existing safety, staff and transfer checks still take priority. The local intent screen remains in the path for free speech. A failed required screen still follows the existing safety policy.
2. In services/api/main.py, reply_for uses desk_dialogue to separate a new conversation from a verification attempt. Clear commands and explicit public requests take short paths. A question about an unfinished booking can read the actual saved preferences. A directory question during identification can read the roster without choosing a new doctor.
3. Open conversation uses local Qwen through model_gate. The request includes the current message, task, language, evidence options, communication mode and a compact summary of recent subjects. The summary uses up to four topic groups from the last twelve turns on this call. It omits earlier transcript text, credentials, patient records and actual dates. A reset stops history traversal. The current message itself may contain private speech and needs a trusted local model host.
4. In dialogue_tools.py the model can plan an ordered public lookup or write a short question about the caller's goals. It can suggest empathy, hesitation or human assistance. A narrower output format handles evidence selection. Generated wording passes language, vocabulary and form checks. The backend supplies facts, verification explanations, directory results, commitments and operational outcomes. This division limits expressiveness, especially for Hindi, and some replies are still fixed.
5. The public tools read current knowledge_sections rows. The original status, language, date and revision rules apply again when a response is committed. Absent or conflicting passages cause abstention for that part. A follow-up such as “the second one” refers to ordered subjects on the same call. It never selects a doctor or slot. The first citation stays in answer_sources for compatibility. Each additional source is in the turn metadata and audit events.
6. The model has no direct booking, identity, cancellation or record tools. A suspected privacy objection freezes the draft. A return request and a separate uninterrupted agreement are needed to resume collection. A clear refusal retires the pending identity draft. It does not cancel a hospital appointment. If the planner fails after safety screening, a single clear public subject can still use reviewed information. Ambiguity gets a clarification.
7. A new optional conversational flag tells the worker to use the usual 0.52 s speech pause on an aside, then restore the 1.6 s digit pause on resumption. The private audio gate remains separate. Changing language or reconnecting must not make an aside authorize a private upload.

## Inspecting a test call

The startup migration adds nullable turns.dialogue (JSONB). Older turns may have no value. No backfill is required. The API clears this metadata with the transcript in retention.py. No separate raw prompt or model response log was added. The older decided_by column alone cannot tell you who wrote the reply.

```sql
SELECT at, ms, decided_by, dialogue->>'author' AS author,
       dialogue->'topics' AS topics, dialogue->'sources' AS sources,
       dialogue->'steps' AS steps, dialogue->'dispatch' AS dispatch,
       dialogue->>'recovery' AS recovery
FROM turns WHERE call_id = :synthetic_call_id ORDER BY at;
```

An intent model can be consulted even when the final sentence comes from the backend. The author field describes the wording, steps describes decision sources, and dispatch records timed inference attempts in the deferred execution loop. Shared inference and memory hits must not be counted as fresh model calls. Timings exclude the full microphone-to-speaker path.

## Reproduction

Use [the isolated mixed-call environment](QUIET_MIXED_CALLS.md) and the linked synthetic hospital, with a local Ollama instance, no external speech credentials and zero external speech budget. Never use a patient or production database. Run the API and voice unittest suites independently with their test settings. In the isolated API container feed tests/replay_dialogue_v2.py and tests/replay_conversations.py separately to `python -B -u -` on stdin. Both call the running API. Review the returned text as well as the state assertions. For media, use the four commands in the [earlier reception evaluation](CONVERSATION_AUDIT.md) with the local voice and recording fixtures.

## What the tests showed

- **Seven calls and 33 transcript turns.** Compared the same prompts on c138a5f and the revised API. Fourteen turns asked for 18 specific facts. I counted a fact only when the full matching approved demo passage appeared in the reply. The earlier build returned 4/18 passages and all requested facts on 2/14 turns. The revised build returned 18/18 and 14/14 respectively. The last run recorded 18 backend replies, 14 guide replies and one reply with model wording plus a tool. A model can still have selected a passage or screened a message in the other groups. The revised harness checks the text, topic, booking, handoff, triage and failed verification counters. This is a small development set chosen to expose known weaknesses. Exact matching can miss a valid paraphrase and cannot detect every irrelevant extra sentence. These results measure neither speech recognition nor general conversational accuracy.
- **Three additional calls and ten turns.** Pass `--indirect` to the new replay. The model selected companions, canteen and parking for indirect wording. A refusal combined with a pharmacy question ended the identity draft and answered the public question. A caller saying they were lost and needed help initially got taxi directions because “here” matched the title “Getting here”. After removing generic heading terms, the caller got a question about their goal. A request for department advice about a rash produced the directory listing and the existing non-urgent clinical referral. No new booking was started for that question.
- **Earlier 22-call regression set.** The 90 turns included five explicit human requests and two urgent requests. Both versions produced the seven expected handoff records, zero unexpected bookings and zero failed verification attempts. The single bare phone retry followed a rejected readback. An earlier pass under resource contention took up to 12.30 s of server time on an uncertain turn. The final warm replay peaked at 6.18 s. Repeated runs reuse intent memory. They are not controlled latency comparisons.
- **Quiet voice runs during development.** Six English turns passed with first received audio in 2.51–6.78 s. The first Hindi run missed the expected refusal response. The database masked that input. An independent synthetic decode reproduced a malformed number token with an extra virama. The revised complete-turn refusal recognizer accepts that variant. Five Hindi turns passed on replay in 1.07–2.88 s. This is a plausible failure mechanism, not proof of the original masked words. A separate 14-turn mixed call acknowledged a time preference, accepted a correction and booked once. The patient, slot, start, source and status matched in both synthetic databases. First audio took 0.97–3.42 s. A separate urgent interruption during verification passed. These media runs exercised successive development builds. The last retrieval changes were verified via API replay.
- **Source and scope.** English and Hindi question audio was generated locally with Piper. The Hindi greeting used DataHive hi_000004 and the mixed call included a recorded English preference from TNI a0390. Timing runs measured end of input to first received audio with no hold detected. Media tests check returned audio and captions, not a human judgment of every word. There was no new WER measurement, cloud speech run, live patient interview or full staff audio connection test.

## Example from the running API

| Caller | Returned speech or decision |
| --- | --- |
| I am thinking about booking an appointment | The receptionist asks which mobile number to check. |
| My mum is coming too. Is it okay for us to come together? | One companion may come with each patient. Children must come with a parent or guardian. |
| Is there anywhere for her to get a cup of tea? | The canteen is on the ground floor of Block C and is open from 7 a.m. to 9 p.m. |
| And is there a place to leave our car? | Visitor parking is outside the main lobby. |
| I don't want to share my number but where is the pharmacy? | That's okay, I'll stop asking. The hospital pharmacy is on the ground floor beside the billing counter and is open from 8 a.m. to 10 p.m. |

These are fixture facts. A hospital must approve its directory, operating hours, permissions, triage wording and staffing arrangements before use. Validate spontaneous conversations with consenting speakers, including short Hindi and code-switched responses. Measure cold and loaded model paths separately. An alert request does not establish staff acknowledgement or connected audio.

API discovery passed 577 tests before the final retrieval and uncertainty guards. The final build passed 163 focused tests from test_dialogue_v2, test_reception_dialogue, test_knowledge and test_hospital_desk, and the three API replays above. The 163 overlap the 577. Voice discovery passed 138 tests. A wait-message timing test failed once during development under load and passed on the rerun. It remains sensitive to scheduling.
