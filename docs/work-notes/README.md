# VOCURA agent handoff

Check out `integrate/pro-iron-consolidation`. The hospital guide is in `79ff182`, cancellation continuity in `7f2afcc`, and supervisor monitoring and handoff recovery in `4f8bf69`.

| Question | Start here |
|---|---|
| What works and what still needs validation? | [Implementation report and test results](../HANDOFF_VALIDATION.md) |
| How do I run the next manual check? | [Two-device LiveKit and handset runbook](../DEMO_RUNBOOK.md#validate-supervisor-audio-on-two-devices) |
| What changed during consolidation? | [Consolidation record](../CONSOLIDATION.md) |
| What did the team originally plan against base `a1bbc81`? | [Historical plan](plan.md) and [original migration table](migration-table.md) |

The historical documents use paths from the author's Windows workstation. Use the repository's [setup instructions](../../README.md) and [.env.example](../../.env.example) to configure your own synthetic environment.

The [patient lookup check](../../services/api/check_browser_lookup.py) exercises the built frontend with Chrome, a local API and a disposable PostgreSQL schema. Build `apps/web`, load the API test configuration and run `python check_browser_lookup.py` from `services/api`. Set `CHROME_BIN` if Chrome or Chromium is outside the default search path.
