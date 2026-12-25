# Continue from here

Paste this into Astra CLI, Claude Code or any other agent:

> Work only in `G:\Vocura-local\Vocura-2.0-S` on branch `feature/vocura-2.0-plus-s`. Read `docs/v2s/STATE.md`, then `docs/v2s/PROJECT_GOAL.md`, then only the current milestone in `docs/v2s/PLAN.md`. Run `git status` and compare it with the files listed in STATE.md; keep all unfinished edits. Continue from "Next step" in STATE.md. Update STATE.md after every finished step. When you stop, record what is done, what is half done and the exact next step.

## Rules for every agent
- One writer per file. Give agents separate files, and let nobody review their own work. Two agents at a time keep within the usage limit.
- The owner allows commits and pushes to this branch without asking, once a milestone's full run passes and an independent review has no open blocker. Commit messages must not mention any AI tool. Never switch branch, merge, reset, stash or discard edits. Never commit `VOCURA-Team-Roadmap/`.
- **Since 2026-12-25:** do not commit or push the current work until the owner has approved the final report. The legacy engine is the priority and the event engine's promotion is paused. See "Engine decision" in STATE.md.
- The owner asked to continue through M9 without stopping. Still ask first for: paid or outside services (the M8.1 trial), spending, live hosting, real mail, real carriers.
- The website follows the newest redesign on Charan's branch: fetch it and copy, never merge.
- The demo's containers may be stopped if they block the lab.
- Never touch `G:\Vocura-local\Vocura`, its database, `/root/vocura.env` or its launchers. Never run `docker compose down -v` or `wsl --unregister`.
- Never run plain `docker compose` here: `compose.yaml` is named `vocura`, so it would act on the demo. Use `tests/v2s/v2s.sh`.
- No paid services, outside inference, model downloads or real patient data. Never print secrets.
- Do not copy SAHAY code, prompts or data. It has no licence.
- For this project the owner replaced CLAUDE.md's limit on model wording: fuller replies are allowed. Warning checks still run before the model, and the backend still owns facts, identity, consent and writes.
- Write the test first, report failures honestly, and do not raise limits to hide them.
- Never open test sets named locked, blind, holdout or fresh. The locked conversations run once, whole, on finished code.

## Lab commands (PowerShell)
```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh <command>
```
`start`, `stop`, `build` (after every source edit, then `start`), `test all|lab|api|api_raised|hospital|voice`, `replay <file>`, `audio <file>`, `egress`, `release`, `manifest`. Logs are in `.runtime/v2s/`. Stop the demo before running tests.

## How a milestone is tested and committed
1. Copy only the finished files to the clean copy `.runtime/v2s/int` and run its own `tests/v2s/v2s.sh`. Other agents keep working in the main folder.
2. `.runtime/v2s/scripts/` (not in git) holds helper scripts: `final1.sh` builds and runs every test, `call.sh <book|early|hindi|mixed|drop|back>` makes one live call from Windows, `event1win.sh` makes six on the new engine and puts the old one back. They name a temporary folder of an earlier session, so correct the paths first.
3. Stage tested files with `git --work-tree=.runtime/v2s/int add -- <files>`, and documents from the main folder. Write evidence, update STATE.md, commit, push, and compare with `git ls-remote`.
4. `v2s.sh` ignores shell variables. Settings come from `/root/vocura-v2s.env` in WSL. Put any test setting back afterwards.
