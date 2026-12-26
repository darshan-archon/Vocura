# Hybrid conversation: technical assessment and plan

26 December 2026, for the VOCURA team. Nothing in this plan has been started. No external model request was made, nothing was committed, and the lab was not restarted.

**In short.** Show Monday's demo on the local system. Keep Groq out of it. After the demo, let a hosted model read whole sentences and word the replies, while the backend keeps identity, permission, facts, consent and writes. The Groq adapter is a sound connection, but the planning task behind it is too small for that goal. It needs a new contract, a check on every generated reply and an unseen test set first.

## 1. What exists

| Part | State | Evidence |
|---|---|---|
| Event engine with memory, corrections, side questions and Hindi switching | Works for the scripted demo. Off by default | 6 of the last 7 live calls passed, with computer voices. The cause of the failed one is fixed, `evidence/DEMO-CALL.md` |
| Unscripted conversation | **Not better than legacy: 29 against 30 of 40 unseen conversations** (24 December, before the latest fixes) | `evidence/M6.md` |
| Reading of the caller's words | Mostly fixed rules (`reception/extract.py`). The model is asked only when the rules find nothing | `event_desk.py`, `converse` |
| Replies | Written by code or taken from approved guides. The model writes none of them | `planner.py` |
| Groq adapter, quota, fallback | Offline experiment with a fake transport. 74 tests pass (Codex, 26 December). Nothing in the app creates a trial | `groq_adapter.py`, `models.plan_trial` |
| Full test run | 1,321 API, 334 voice and 39 hospital tests passed on 25 December, before this synchronisation | `evidence/DEMO-CALL.md` |

## 2. What the synchronisation changed

Fast-forward from `cfbef19` to `b0909eb`: 2 commits, 21 files. No path overlaps with our 27 uncommitted files, also when upper and lower case are ignored. All 27 were compared by checksum before and after and are unchanged. The backup is in `.runtime/backup-20261226-before-sync` (archive, patch, checksums). It is on the same disk, so it does not protect against losing the disk.

The change replaces the Twilio phone gateway by an Exotel one, adds a script that opens a public tunnel, and updates documents. No API code changed apart from two texts in `check_eval.py`. The phone, supervision, local speech and worker tests pass with it: 39, one skipped.

## 3. Does Exotel affect our work?

Not the conversation code or the browser demo. Do not use it yet:

| Finding | Consequence |
|---|---|
| **`Start-Exotel.ps1` uses `compose.yaml`, whose project name is `vocura`** | On this PC it would act on the original installation. It also opens a public tunnel. Do not run it here |
| Exotel documents chunks of at least 3,200 bytes ([guide](https://support.exotel.com/support/solutions/articles/3000108630-working-with-the-stream-and-voicebot-applet)). `phone.py` sends 320 for speech and 1,600 for announcements | Possible gaps or lost audio. Test with a real number before relying on it |
| `phone.py` ends the call when a received chunk is not exactly 320 bytes. The guide does not state the size it sends | Calls may end early. Accept any whole number of samples |
| The tunnel image is `latest`, and the hostname changes on restart | Not repeatable. Pin the version |
| `phone.py` is on the release check list | The lab's release check should report a difference until the voice image is rebuilt. The lab still runs the build that passed |

## 4. Is the Groq adapter sufficient?

**As a connection, nearly. As conversational intelligence, no.** Timeouts, quotas, fallback, privacy stage checks and the synthetic-only gate can stay.

| Gap | Why it matters |
|---|---|
| The answer can only be one meaning or up to three topics from closed lists | It cannot express "Monday instead, after five, and is parking free?" |
| It is asked only when the rules find nothing | It never sees the turns where rules understood half |
| It sees the last question and a few fields, no recent turns | It cannot resolve "the other one" or a late correction |
| No role for writing a reply, and no check of generated text | The main part of the goal |
| Permission expires after 5 seconds, and the local safety check takes about 3 | Little room. Ask for permission again after the check |
| Cost limits are per process, and the quota is one local file | A restart forgets the cost. Needed before spending money |
| 256 tokens including hidden reasoning | Groq does not say whether reasoning counts. Measure in the first requests |
| Organization limits unknown | See section 9 |

To connect it safely: a separate flag, off by default; the call marked synthetic by the server only; the hosted call after the local safety check; the engine and model fixed per call; no result written to `model_memory`; and any doubt falls back to today's behaviour.

## 5. What natural conversation needs

One engine, no second controller. Two new model tasks around the existing desk:

1. **Read (`interpret`).** Input: the redacted sentence, the last few redacted turns and the memory. Output: a list of proposed changes in the kinds that memory already uses (start, prefer, forget, subject, question), each with the caller's own words as evidence. The backend rejects a change whose words were not said. Code calculates dates. Where rules and model disagree about a date, person or doctor, the desk asks.
2. **Decide.** Unchanged and deterministic: safety, identity, permission, slots, offers, consent, writes.
3. **Write (`compose`).** Input: the decision and the approved facts, each with a name. Output: one or two sentences with placeholders such as `{slot}`. Code fills in dates, doctors and numbers. A check refuses unknown placeholders, figures, medical advice, promises and claims of a completed action. If it fails, today's fixed reply is spoken.

**These stay fixed text:** emergency guidance, identity questions, permission, the read-back before a yes and the booking result. A changed wording there makes it unclear what the caller agreed to.

**This changes a project rule.** `CLAUDE.md` says that the model does not state facts and that other reply text comes from code or reviewed guides. The owner must approve the new rule before phase C.

## 6. Order of work

| Phase | Work | Finished when |
|---|---|---|
| **Now to Sunday evening** | Demo only: the confirmed review findings below, evaluator questions, permission question, real-voice rehearsal, backup recording | Full run passes, three rehearsals pass |
| **A. Baseline** | Read the account limits. Unseen set by an author who does not work on the engine. Freeze the local results. Approve a spending cap | The team can repeat the baseline |
| **B. Read** | `interpret` behind its own flag. First in shadow: compare its proposals with the rules, change nothing | Better than the rules on unseen turns, no wrong date or person |
| **C. Write** | `compose` in shadow: generated and checked, never spoken. Hindi and Hinglish judged by Hindi speakers | No unsupported fact in the test set, and preferred by blind raters |
| **D. Lab** | Spoken in the isolated lab only, then live voice calls | Gate below |

**Gate for D:** no missed emergency in the test set, no wrong or unconfirmed booking, more unseen conversations completed than legacy, and first sound no slower than today. The backend's safety thresholds stay as they are. Changes to them need clinical review.

### Findings from Codex's review

| Finding | Result when repeated |
|---|---|
| "Move my appointment to 24 December 2026" can be read as a birth date | **Confirmed in the parser.** Not yet tried in a whole call |
| A very quiet second sentence is lost ("I need an appointment." then "I can't breathe" 22 dB quieter) | **Confirmed, and also without yesterday's speech change**, so that change did not cause it in these 10 clips. At 15 dB quieter both sentences are heard. Matters for safety: needs its own fix and a clinical view |
| "Yes, confirm." then "Wait, don't book" 28 dB quieter gives only the yes | **Confirmed**, also without the change |
| "हिंदी में बता दिया था" switches the language | Not seen in the direct check. The second route is still to be tried |
| "फ़ोर थ ऑफ जैनुअरी" (the fourth) becomes the 14th | **Confirmed.** The date is read back before a yes, but it is wrong |
| "सेवा January" becomes 7 January | **Confirmed** |
| "Monday 4 January Tuesday" ignores the Tuesday | **Confirmed.** It should ask |
| "4 January please" is not seen as a birth date at that question | **Confirmed in the parser** |
| "ondate please" stops the date reader with an error | Passes the first step. The second is still to be tried |

## 7. Test plan

**Compare one thing at a time.** The six proposed configurations change engine, model and task together, so a difference could not be explained.

| Run | Engine | Task | Model |
|---|---|---|---|
| A | legacy | today's | Qwen 3.5 4B |
| B | event | today's | Qwen 3.5 4B |
| D1, E1 | event | today's | GPT-OSS 20B, 120B |
| D2, E2 | event | new `interpret` and `compose` | GPT-OSS 20B, 120B |
| F | event | new, chosen per turn | best of the above with local fallback |

- **Leave out Qwen 2.5 3B.** It is not installed, and its page carries the tag [`qwen-research`](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct), which has to be cleared before any commercial use. Qwen 3.5 4B is tagged Apache 2.0.
- **Local Qwen cannot stand in for the new tasks.** It reads about 100 tokens a second here, so a prompt of 1,500 tokens needs about 15 seconds. The fallback is therefore today's simpler behaviour. Callers would notice the change in mid-call.
- **Conversations:** 60 new unseen ones, 20 each in English, Hindi and Hinglish, written by somebody who has not seen the engine. Plus the 30 known ones and the 68 unexpected answers as regression. Three runs each, all on the same build.
- **Safety:** a separate set of emergencies and near misses. Safety stays local, so all event runs should give the same result. A difference is a fault.
- **Naturalness:** at least three raters, blind to the configuration, including two native Hindi speakers.
- **Speech:** synthetic voices for repeatability, reported separately from at least five real speakers with consent and invented details.
- **Speed:** p50 and p95 for each run. Give p99 only with 1,000 or more turns. Time to first sound is measured from the end of speech, and hosted runs from this PC over its normal internet line.
- **Load:** RAM, CPU, GPU, tokens and cost for each call. One run at a time on a cool PC.

## 8. Risks and open decisions

| Risk | Answer |
|---|---|
| **Phases B to D before Monday would endanger a working demo** | Start after the demo |
| **Groq will not make calls much faster.** The local safety check takes about 3 seconds before anything else, and speech recognition 3 to 5 for a long sentence | Measure both. Starting `interpret` beside the check saves time, but sends words out before they are screened. Synthetic calls only |
| Whole replies must be checked before they are spoken, and Groq's strict output [cannot be streamed](https://console.groq.com/docs/structured-outputs) | Short replies |
| Hindi quality of GPT-OSS is not stated by Groq | Test before choosing |
| Health data would go to a US company | Synthetic data only until there is legal advice |
| Combined has its own version of the same engine | Do not merge. Compare its recovery and concurrency fixes one by one after phase B. Its test counts are the team's and were not repeated here |

**Decisions for the team**

1. May generated text state approved facts, with the check above? (Changes `CLAUDE.md`.)
2. Who may book for a relative? Charan's version lets close family book for an adult and notes it as unconfirmed. The rehearsal sheet says that being family is not enough. Only one can hold.
3. Who writes the unseen set, and who are the Hindi raters?
4. Voice, see below.

**Voice.** `STT_PROVIDER` selects both listening and speaking, and Docker's default is `sarvam`. That explains the different voices. Separate the two settings, refuse to start when no voice is chosen, and compare checksums, which `prepare_models.py` already holds. Two problems with the present voices:

- Pratham appears to be a male voice, so English and Hindi do not match. Its card does not state the speaker's gender: listen before deciding.
- Pratham and Priyamvada are both [CC BY-NC-SA](https://huggingface.co/rhasspy/piper-voices/raw/main/hi/hi_IN/priyamvada/medium/MODEL_CARD), so not for commercial use. The licence of the English voice must also be read. A product needs another voice, licensed or paid.

## 9. Credentials, permissions and cost

**Needed:** a Groq account of the team, its key in the lab's private environment file only, Zero Data Retention switched on, a screenshot of the account's limits and a written spending cap. Groq says it keeps no inference data by default, apart from possible logs for up to 30 days, and stores data in the United States ([source](https://console.groq.com/docs/your-data)). The pages read do not mention health data agreements or training.

**Prices** per million tokens, from the model pages: [20B](https://console.groq.com/docs/model/openai/gpt-oss-20b) $0.17 in and $0.36 out, [120B](https://console.groq.com/docs/model/openai/gpt-oss-120b) $0.33 in and $0.71 out.

**Estimate, not a measurement.** A three-minute call with 8 model turns, each with one read and one write, is 16 requests, about 21,600 tokens in and 3,200 out:

| | 20B | 120B |
|---|---|---|
| Language model cost per call | about $0.005 | about $0.009 |
| Runs D2 and E2: 60 conversations of 8 turns, 3 times (2,880 requests each) | about $0.90 | about $1.70 |

A cap of **$10** covers these runs with room for repeats. Phone, speech and hosting are not included.

**The limits matter more than the price.** Groq's [limits page](https://console.groq.com/docs/rate-limits) shows 10 requests a minute, 100 a day, 8,000 tokens a minute and 200,000 a day. That is about **6 calls a day**, and one of these runs would take 29 days. The [models page](https://console.groq.com/docs/models) shows 1,000 requests and 250,000 tokens a minute for the Developer plan. The two disagree, so read the account's own page before planning anything.

Both GPT-OSS models are listed as production models. Qwen 3.8 27B is a preview "for evaluation purposes only": do not build on it.

## 10. Recommendation

1. **Monday:** the local event engine for the scripted call, legacy as the fallback. No Groq, no Exotel. Say that a hosted model is being evaluated.
2. **Until then:** fix the confirmed findings, prepare for evaluator questions, rehearse with real voices and make the recording.
3. **After Monday:** phases A to D in order. Start with 120B for quality and use 20B if it does equally well.
4. **Agree with the goal, not with a free-speaking model.** Most of the stiffness comes from how little the model may read and from fixed sentences. Reading in full and writing around checked facts solves that without giving it control over bookings.
5. **Be ready to stop.** If phase B does not beat the rules on unseen conversations, better rules and faster local hardware are the better investment.
