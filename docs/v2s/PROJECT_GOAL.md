# VOCURA 2.0+S: goal

**What we are building.** One voice receptionist for a hospital outpatient desk, in English, Hindi and Hinglish. It holds a natural conversation, remembers corrections, answers side questions, books safely and hands over to staff without talking over them.

**How.** One hybrid-first application. Local, cloud and hybrid are provider settings, never separate builds. The language model understands and words the conversation. The backend alone decides facts, identity, permission, confirmation and hospital writes.

**Where we want to reach (end of Phase 1, all local):**
- The reference journey works: appointment for a mother after 5 PM, parking question, switch to Hindi, day change, interrupted offer, request for a person.
- A verified booking creates exactly one hospital appointment, even after a lost reply.
- Interruption stops speech within 250 ms (P95). Takeover control reaches the voice worker within 300 ms (P95).
- First useful audio under 3 s (median, one caller). Report the real number, even if it misses.
- Zero external inference. `V2S_ENGINE=legacy` restores the old behaviour.

**Later, each needing separate approval:** Phase 2 one managed speech service, Phase 3 measured routing, Phase 4 private deployment, optional M9 documents and phone carrier.

Full design: `VOCURA-Team-Roadmap/VOCURA-2.0+S-Architecture-Rebuild-Plan.md`. Approved build plan: `docs/v2s/PLAN.md`. Live status: `docs/v2s/STATE.md`.
