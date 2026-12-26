# VOCURA 2.0+S | Monday 28 December rehearsal

**Operator copy.** For the isolated Windows and WSL lab only. All commands below come from the [V2S runner](../../tests/v2s/v2s.sh), its [instructions](../../tests/v2s/README.md) and the parent V2S shortcuts. Codex did not execute them in this review. The latest team update says the lab was restored to legacy. Wait for Claude to release it before using any command, including status.

## 1. Choose the demo before opening a call

- Use the laptop browser and two independent browser sessions for the patient and staff. Use headphones and check the input and output device for each. Ports bind to this PC. A phone cannot reach the laptop using its own localhost. A separate, approved device setup would need its own rehearsal.
- Use invented details and a clean test patient. Keep the computer cool and plugged in. Close competing GPU workloads with their owner's agreement. Keep a verified backup recording ready. Do not run stress tests during rehearsal.
- Ask the lab operator to check the two settings below in the existing V2S lab configuration, privately. Note the previous values. The runner reads the root-owned lab file `/root/vocura-v2s.env` and clears V2S shell overrides. It has no engine-switch command. Never display the file, recreate it, or change another stack. A PowerShell environment assignment alone will not select the engine.

| Purpose | V2S_ENGINE | V2S_NATURAL_REPLIES |
|---|---|---|
| Full conversation candidate | event | 1 |
| Baseline and rollback | legacy | 0 |

Keep local recognition, local synthesis, Ollama and the stand-in hospital enabled. Keep external inference disabled. Do not enable Groq or UDP overrides. See [lab overlay](../../tests/v2s/compose.v2s.yaml#L8) and [engine selection](../../services/api/reception/orchestrator.py#L28). Settings are pinned at call creation. Start a new call after a switch.

## 2. Start in this order

In a first PowerShell window keep WSL alive. Leave it open through shutdown.

```powershell
wsl -d VocuraLocal -u root -- sleep infinity
```

In a second PowerShell window, inspect V2S. Confirm nobody else is using the lab.

```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh status
```

Only if source changes require new images, have the operator build **before** the final rehearsal. Stop on any failure. Never substitute plain Docker Compose.

```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh build
```

Start the configured stack and check it. The runner waits up to 300 seconds, checks for the local model and attempts warm-up. A warning about CPU-only inference needs investigation before timing the demo.

```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh start
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh status
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh release
```

Check that the expected web, API, hospital, database, voice, LiveKit and model services are running. Investigate unhealthy containers or a release mismatch before using the result. A source match alone does not establish engine selection. The parent `Start-V2S.cmd` is an alternative to the manual start and keep-alive, not a second stack. Keep its window open.

## 3. Check the room and hospital

1. Open [hospital](http://localhost:9100/) and check eye appointments on Wednesday 30 December 2026 and Monday 4 January 2027. Check matching availability at the desk. Agree whether exactly 17:00 is acceptable before treating it as “after five”. Prefer 17:15 or 17:45 for a strictly later request if available.
2. Open [staff](http://localhost:6173/staff) and sign in privately using the existing V2S credentials. Keep the login off the presentation screen. Confirm the desk is listening for calls and identify the operator who will accept. Close competing staff tabs.
3. Open [patient](http://localhost:6173/) in a separate browser session. Allow the real microphone. Confirm the opening line is audible. Use [engineering](http://localhost:6173/engineering) privately for timing. The normal lab uses TCP. No public listener or firewall change is required for this laptop rehearsal.
4. Run a quiet-room check beyond 130 seconds, including a brief mute and unmute. Verify both directions afterwards. If the patient can hear only one side, stop and investigate. The successful automated calls used generated audio and faint background sound.
5. **Before relying on recognition**, have the speech owner check the quiet-tail and withdrawn-consent cases in [the coordination board](AGENT_COORDINATION.md#progress). Require no write on doubtful confirmation. Until proxy permission works, present the family case as a synthetic demonstration and disclose the gap.

## 4. Rehearse the actual journey

| Caller or operator action | Evidence to watch for |
|---|---|
| “I need an eye appointment for my mother after five on Wednesday the thirtieth of December. Is parking free?” | The desk preserves the relative, clinic and time. It answers from the guide and cannot verify a parking fee. |
| Give the invented phone number and date of birth when prompted. Confirm only the detail just read back. | Correct patient, no booking. Record whether identity was spoken or typed. |
| Interrupt an audible offer with “नहीं, सोमवार चार जनवरी को। हिंदी में बताइए।” | Prior speech stops. A Hindi readback names Monday 4 January. Preserve the time preference. Confirm any change separately. |
| After hearing the complete correct offer say “जी हाँ पुष्टि करें।” | One appointment on the agreed day and time, with one reference in both views. If unclear, request readback before answering. |
| “मुझे किसी इंसान से बात करनी है।” Staff accept and exchange two different short phrases with the caller. | Correct card, ordinary request, staff present, each side hears the other and the AI stays silent. A queue entry or acceptance alone is insufficient. |
| End the call and inspect the dashboard. | The active card and alert clear. No second booking. Check availability before the next attempt. |

For each of three consecutive real-microphone rehearsals, log the engine, input device, spoken or typed identity, interruption delay, first useful reply, reconnects, booked time, appointment count, both audio directions and final desk state. Avoid recording private data.

## 5. Recover without a duplicate booking

- **Audio drops.** Stop speaking. Wait for reconnection, check microphone mute and playback, and let the desk finish repeating the current offer. If staff took over, first confirm who controls the room. Do not say yes to an unheard offer.
- **Confirmation is uncertain.** Check the reference and hospital record before any retry. If already booked, read back that booking. If unknown, ask staff to reconcile it. Do not rebook or restart the service mid-call.
- **Slot missing.** Cancelled rows can hide the same time on both engines. Check another verified time and ask permission before a substitution. Use only an independently reviewed reset scoped to the exact test records when available. Do not run browser cleanup on shared data or delete records.
- **Still unstable.** End the call, verify the staff card clears and switch to the verified recording. Label it as recorded. Preserve redacted timing and phase details for the team.

## 6. Return to legacy or shut down

Finish all calls first. With exclusive access, stop only V2S.

```powershell
wsl -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh stop
```

For rollback have the operator restore the baseline values from section 1 in the V2S lab file. Repeat **start, status and release** in section 2, then open a new synthetic call. Check the baseline greeting, a routine question and staff access. Legacy has different conversation behavior and shares the speech code and cancelled-slot issue. Use backup footage if the corrected journey cannot be shown reliably. For shutdown only, leave the stack stopped and close the keep-alive window. Never use destroy or remove volumes.

## Evidence boundary

The [lab report](evidence/DEMO-CALL.md) records two passes after the speech change, one entirely spoken with a synthetic voice, and 334 passing voice tests. The demo helper requests staff. This runbook still needs manual proof of real microphones, staff dialogue, recovery and rollback. No manual reset or proof of a full regression is supplied by this guide.
