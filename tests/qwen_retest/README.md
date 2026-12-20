# Replaying the reception repair benchmark

See the [results and decision](REPORT.md), [before and after observations](comparison.json), [paired measurements](summary.json) and [earlier benchmark](../qwen_v2/REPORT.md). All examples use synthetic records. Nothing here should be pointed at a hospital system.

## Read the saved evidence offline

From the repository root, Python 3.11 or newer, without `-O`. These commands use no services. The last command rewrites comparison.json from saved measurements and asserts that both versions received the same prompts and that both retest arms got the same challenge inputs and interruption audio.

```powershell
python -B tests/qwen_retest/prepare.py
python -B tests/qwen_retest/summarize.py
python -B tests/qwen_retest/compare_results.py
```

The generated scripts reuse the first harness. prepare.py copies scripts and overlays only, plus the optional local synthetic PCM fixture. It appends the decode timer and independent challenge run. The source check in verify.py compares exact bytes with runtime.json, including line endings and test files. Use it on the original tree or immediately after recording a new run. A later commit or different line endings can fail that check. The printed digest under base is the parent revision at collection time. Source hashes capture the working copy.

## Run again on a local Windows test machine

Use a separate disposable working copy. The runner **replaces recorded results** in this folder. Preserve existing recordings first. See the [host requirements and measurement definitions](../qwen_v2/README.md). Use a development-only Compose stack with the default 4B selectors for the preflight and empty provider credentials in the isolated stack. No other traffic should be active. Keep the vqbench3 and vqbench4 project names and the private runner port free. Use PowerShell 7 at the repo root.

```powershell
pwsh -NoProfile -File tests/qwen_retest/paired.ps1
```

The isolated Ollama server reuses the two installed tags on port 11446. The API and voice worker import the checked-out sources via the recovery mounts. Main arms run 3B then 4B. Fresh validation runs 4B then 3B with a new database per arm. The main speech calls synthesize the same words separately. For interruption only, the two arms reuse identical PCM. New clones can generate new samples. Check same_pcm_as_baseline before interpreting an interruption difference across versions. No human voice or patient data is included.

For the additional pause probe, run the following once while the isolated 3B voice service is healthy **after** the timed scenarios and before the corresponding teardown. The checked-in pace.jsonl was captured separately on the same code. This probe is excluded from paired timings.

```powershell
docker exec vqbench3-voice-1 python -B -u /bench/pace.py
```

If interrupted, check the private Docker project first. With its database still running use the generated `./tests/qwen_retest/stack.ps1 3 down` or the equivalent for 4, only for the test project you started. The script checks the test database secret prefix. Stop the dedicated runner with `python -B tests/qwen_retest/stop.py` after verifying runner.pid belongs to that run. Do not stop the normal development model service.

## Interpretation

* api, extra, unique and validation files hold typed API turns and DB observations. Some end with a separate count row. challenge tests route choice separately. A routing match does not imply a useful reply.
* stream measures a separate model probe. The real application waits for validated output. First streamed content on the probe is not patient audio.
* voice and barge hold measured receiver events. early in voice*.trace.jsonl is work overlapping the silence window. The stt measurement starts at the normal final endpoint and now includes only the remaining work. Use comparison.json for the entire interval from end of input through recognition. Do not add overlapping durations.
* Read the original test matrices before interpreting counts. These are bursts at 1, 2, 3 and 5 simultaneous API calls and single-room audio scenarios. They cannot establish sustained multi-room capacity or safety on hospital traffic. review.csv is a blinded worksheet for a future human review.

## Recheck the follow-up

The full timed benchmark is preserved at commit 9046435. For the subsequent functional follow-up, run `pwsh -NoProfile -File tests/qwen_retest/followup.ps1` from the final tree in the same isolated setup. This overwrites the followup outputs only, uses a fresh test project per tag, and stops the private runner. The final checks compare both runs to the original challenge and inspect actual guide use, registration state, partial digits and emergency handling. followup-source.json records changed service file digests relative to the timed run.
