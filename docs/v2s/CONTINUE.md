# Continue from here

Paste this into Astra CLI, Claude Code or any other agent:

> Work only in `G:\Vocura-local\Vocura-2.0-S` on branch `feature/vocura-2.0-plus-s`. Read `docs/v2s/STATE.md`, then `docs/v2s/PROJECT_GOAL.md`, then only the current milestone in `docs/v2s/PLAN.md`. Run `git status` and compare it with the files listed in STATE.md; keep all unfinished edits. Continue from "Next step" in STATE.md. Update STATE.md after every finished step. When you stop, record what is done, what is half done and the exact next step.

## Rules for every agent
- One agent works at a time. Finish or record your step before another agent starts.
- Never commit, push, switch branch, reset, stash or discard edits. The owner makes every commit.
- Never touch `G:\Vocura-local\Vocura`, its database, `/root/vocura.env` or its launchers. Never run `docker compose down -v` or `wsl --unregister`.
- Never run plain `docker compose` here: `compose.yaml` is named `vocura`, so it would act on the demo. Use `tests/v2s/v2s.sh`.
- No paid services, outside inference, model downloads or real patient data. Never print secrets.
- Do not copy SAHAY code, prompts or data. It has no licence.
- For this project the owner replaced CLAUDE.md's limit on model wording: fuller replies are allowed. Warning checks still run before the model, and the backend still owns facts, identity, consent and writes.
- Write the test first, report failures honestly, and do not raise limits to hide them.
- Stop at the end of each milestone for the owner's commit and approval.

## Lab commands (PowerShell)
```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh <command>
```
`start`, `stop`, `build` (after every source edit, then `start`), `test all|lab|api|api_raised|hospital|voice`, `replay <file>`, `audio <file>`, `egress`, `release`, `manifest`. Logs are in `.runtime/v2s/`. Stop the demo before running tests.
