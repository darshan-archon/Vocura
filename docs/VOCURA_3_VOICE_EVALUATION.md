# Vocura 3.0 voice evaluation

**Human execution — NOT RUN.** No consenting adult participants, microphones or listeners were available. Zero people, sessions, recordings, utterances, attempted tasks, completed tasks, failed tasks, unusable recordings, withdrawals and human-file deletions. English, Hindi, mixed and all conditions each have zero observations. Human WER, CER, recognition of critical details, language accuracy, subjective ratings, success rates, first audible latency and confidence intervals are undefined. This is neither clinical validation nor a test of Indian accents.

## Final code rerun · 26 December UTC

**MOCK-TESTED transport to provider, actual local media.** After the interrupted-booking repair the same four definitions produced four approved answers and four completed playout receipts. From the worker receiving the transcript to the first nonquiet subscriber frame the median was 984.5 ms, nearest-rank p90 and p95 and maximum 1076 ms. The individual intervals were 1076, 953, 940 and 1016 ms. API plus worker times were 379, 304, 373 and 427 ms. Full Piper buffering plus resampling took 595, 539, 442 and 485 ms. Transport to the first signal took 102, 110, 124 and 105 ms. Zero timeouts or empty responses in these four turns. Measured during other local regression activity, without a physical microphone or audio output device. Earlier data below remains a separate run. There is no controlled speedup estimate. [Final media JSON](../tests/evidence/final_media.json).

## Earlier component and media runs

[Machine evidence](../tests/evidence/voice_evaluation.json) · [Environment](../tests/evidence/environment.json) · [External provider boundary](VOCURA_3_GROQ_E2E.md).

AMD Ryzen AI 7 350 / Radeon 860M, Docker Desktop, 16 logical CPUs visible, about 15.2 GiB available to Docker. The standalone offline test caps the container at two CPUs and two OpenMP threads. The media test runs on the same shared host without this cap. Different conditions, no matched speaker or device, no GPU speed claim.

**SYNTHETICALLY EVALUATED.** Two runs of `services/voice/check_local_speech.py` using the same two synthetic utterances, final recognition only, local Piper 22.05 kHz. Four successful component checks in total. The English text requested the next appointment. The Hindi text was a scripted warning. Both recognizers returned the expected words in each run. The check does not send the warning to staff. There is no mixed-language measurement here.

| Workload | Piper English / Hindi s | Whisper English s | IndicConformer Hindi s |
|---|---|---:|---:|
| Other tests running, one utterance per language | 0.46 / 0.40 | 6.28 | 0.39 |
| After first broad gate, one utterance per language | 0.13 / 0.13 | 0.76 | 0.10 |

Each run used 2.0 s English and 1.6 s Hindi generated audio. No production inference bound can be inferred. Track CPU contention, model warmup and VAD end detection separately in a longer controlled comparison. Local Whisper has a long tail here. Do not budget from the faster sample alone.

**Real local transport, MOCK-TESTED provider.** `python -B -X utf8 tests/v3_cluster.py media` uses two sequential worker processes and four English/Hindi public definitions on a private Docker network. A transcript enters the real worker completion callback. The API is reached over HTTP. Primary intent and Groq HTTP responses are simulated. The mock session captures the actual text and checks the definition. Piper en_US-lessac-medium / hi_IN-pratham-medium generates full buffers. The harness resamples to 48 kHz mono and publishes actual frames. A second LiveKit participant records the first frame with sample magnitude above 100. All four had a nonempty response, local playout and a completed receipt in PostgreSQL. Zero timeouts or failed deliveries in four trials. A completed receipt reports the worker's observation. The test manually supplies callbacks and verifies signal presence, not fidelity, room acoustics, word-level delivery or human understanding.

| Worker / turn | Callback to reply ms | Full TTS buffer and resampling ms | Ready to subscriber signal ms | Callback to signal ms |
|---|---:|---:|---:|---:|
| 0 English | 521 | 959 | 116 | 1596 |
| 0 Hindi | 451 | 848 | 127 | 1426 |
| 1 English | 380 | 643 | 127 | 1151 |
| 1 Hindi | 442 | 594 | 120 | 1157 |

For four turns median callback-to-signal was 1291.5 ms. Nearest-rank p90, p95 and maximum were 1596 ms. All times from Python perf_counter within each worker. No microphone, endpoint detection, ASR, live Groq, actual interruption, device speaker or first audible timestamp on this path. No amount of adding unrelated test times gives the missing first-audible metric. The [distributed report](VOCURA_3_DISTRIBUTED_RELIABILITY.md) measures urgent API responses separately. Time to visible staff alert, response and two-way audio remain **NOT RUN**.

## Reproduce offline components

Run in PowerShell in the Vocura checkout. `docker inspect` selects only the existing read-only model source. The local image and models must already exist. No pull, Compose changes or deployed database access.

```powershell
$source=(Get-Location).Path
$models=docker inspect vocura-voice-1 --format '{{range .Mounts}}{{if eq .Destination "/models"}}{{.Source}}{{end}}{{end}}'
if(-not $models){throw 'Missing voice models'}
docker run --rm --network none --pull=never -v "$($models):/models:ro" -v "$source/services/voice:/app:ro" -w /app --cpus 2 -e SPEECH_MODELS=/models -e STT_PROVIDER=local -e LOCAL_HINDI_MODEL=indic -e HF_HUB_OFFLINE=1 -e OMP_NUM_THREADS=2 vocura-voice:latest python -B check_local_speech.py
exit $LASTEXITCODE
```

## Volunteer protocol for an authorized operator

Read aloud before recording in the person's preferred language. Provide a contact and withdrawal method first.

> We are testing a simulated hospital receptionist. This is voluntary and for adults only. Please use only the fictional examples. Do not share your name, phone, patient number or medical history. We will record your voice and compare it with a transcript and the receptionist's answer. Your voice can identify you. The evaluation team will keep these files under a random code in a private encrypted local folder for at most seven days. We will not send them to external AI services. You may skip anything, stop, or ask us to delete the recording and results using your code. There is no effect on your care. Do you agree to participate and separately agree to recording?

Require an explicit yes to both. No recording of consent or bystanders. Hand the participant their code. Stop immediately on withdrawal. The switch records an operator attestation, never substitutes for consent. Supply `$vault` as an existing private encrypted local directory outside the repository, cloud sync, indexing and backups. Check OS access permissions and Docker Desktop sharing. The runner rejects repository and UNC roots and checks session paths. A private directory mode where supported does not enforce Windows ACLs or encryption.

```powershell
python -B -X utf8 tests/v3_volunteers.py selftest
# Only after explicit adult consent
python -B -X utf8 tests/v3_volunteers.py init --vault $vault --adult-recording-consent
# Set $code to the generated ID. Add approved clips and references first.
python -B -X utf8 tests/v3_volunteers.py decode --vault $vault --id $code
python -B -X utf8 tests/v3_volunteers.py score --vault $vault --id $code
# On withdrawal or before expiry
python -B -X utf8 tests/v3_volunteers.py erase --vault $vault --id $code
```

Use a local offline recorder, 16 kHz signed PCM16 mono WAV, up to 30 s per clip, `u00.wav` etc. Check every clip for inadvertent personal information before further use. Delete rejected material. Have a second person transcribe verbatim into `reference.json` and label final intended entities before decoding. Keep the original reference separate from predictions. The decoder mounts just the clips, models and worker code read-only using Docker with no network and logging disabled. It uses LocalRecognizer starting in English, with Hindi support, in the same process across the session. It writes new `output.json` and `result.json` in the vault. Do not export transcripts. Do not run real patient, telephony or cloud integrations.

Expiry blocks processing, **no automatic deletion job**. An operator must erase by day seven, delete any recorder originals, notes, observer logs and derivatives, verify absence and confirm withdrawal. Unknown files require private manual review. Deletion does not promise physical erasure. With dummy data the runner refused missing consent, invalid IDs and decoding after withdrawal. Erasure initially failed after withdrawal. The corrected eraser verifies identity of the directory even after opt-in is cleared. Dummy erasure and synthetic scorer checks passed. No real consent, recording, vault or ACL was validated.

## Session design and scoring

Start with quiet speech, the eight starter prompts and new independent variants. Include short, unfinished, hesitant and long answers at ordinary and softer volume, near and farther from the microphone. Cover Hindi fast and slow, Indian English, mixed speech in both switch directions, date/time changes, names, corrected doctor or department, wait, repeat, refusal and a synthetic non-routable phone readback. Separately test moderate noise and overlap with fully consenting speakers only. For a distinct full-call test, use a disconnected hospital simulator and dummy staff desk. Interrupt mid-offer, request a pause, resume and verify the final commitment in both stores. Use one approved warning phrase only after verifying alerts cannot leave the lab. Check visible arrival at the fake desk separately from claim and two-way media. The file decoder does not execute these calls.

Group by language and condition. Keep counts of missing recordings and incomplete tasks separately. Only outputs present are scored. Normalize both sides with Unicode case folding and NFC. Preserve letters, marks and numbers across scripts, split punctuation to spaces and collapse whitespace. No transliteration or numeric rewriting. Token edit distance divided by reference words gives WER, character distance including normalized spaces divided by reference characters gives CER. Record substitutions, insertions, deletions, empty results and exact contiguous normalized entity matches. Inspect dates, numbers, names and corrected values manually for meaning. Language identification is null unless independently captured. Pre-register the primary language per clip. Do not treat a null as correct.

For a future live trial use one monotonic observer clock or calibrated loopback, retain pseudonymous event offsets only. Capture speech end, ASR final, screening complete, decision start, dispatch, first token if streamed, generation end, TTS start, first generated frame, publication, client receipt, physical audible onset and completion. The scorer accepts optional `trace_ms.speech_end` and `trace_ms.audible` offsets. Report missing pairs, failures, interrupt recovery, action completion against the synthetic ledger and median, nearest-rank p90/p95/max for complete pairs. These events are not all instrumented across real devices.

Have independent listeners rate intelligibility, pronunciation by language, accent suitability, pacing, length, mixed-language transitions, naturalness and conversational fit separately. Use 1 unusable, 2 hard to follow, 3 understandable with effort, 4 clear with minor problems, 5 immediately clear and appropriate, or unscored if unavailable. Blind provider labels. Record disagreements, actual words missed, unwanted repetition and failed tasks separately. Never average away a critical error.

## Reproduce the deletion guard with a disposable fixture

```powershell
@'
from pathlib import Path
import sys,tempfile,subprocess,json
with tempfile.TemporaryDirectory(prefix='vocura-no-human-') as vault:
 def test(action,*args,valid=True):
  r=subprocess.run([sys.executable,"-B","tests/v3_volunteers.py",action,"--vault",vault,*args],capture_output=True,text=True)
  assert (r.returncode==0)==valid,r.stderr[-100:]
  return r.stdout.strip()
 test("init",valid=False)
 assert not list(Path(vault).iterdir())
 code="0123456789abcdef"
 root=Path(vault)/code
 root.mkdir(mode=0o700)
 (root/"consent.json").write_text(json.dumps(dict(id=code,adult_opt_in=False,fixture=True)))
 (root/"u00.wav").write_bytes(b"not-a-recording")
 test("decode","--id",code,valid=False)
 test("erase","--id","../"+code,valid=False)
 test("erase","--id",code)
 assert not root.exists()
 assert "PASS" in test("selftest")
 print("PASS: consent refusal, no-consent decoder refusal, invalid id refusal, fixture erasure, synthetic score")
'@|python -B -X utf8 -
```
