"""Read-only release check. Print file differences and speech mode, never credentials.

Name the stack explicitly. compose.yaml says `name: vocura`, so a bare run from any checkout would inspect the demo:
    python tests/check_running_release.py --project vocura --env-file .env -f compose.yaml
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "api": ("main.py", "handoff_recovery.py", "exploring.py", "public_schedule.py", "audit.py", "redact.py", "model_memory.py", "model_gate.py", "speech_rules.py", "hindi.py", "hindi_replies.txt", "safety.py",
            "routing.py", "read_plan.py", "enquiry.py", "runtime_trace.py", "contextual.py", "public_index.py", "spoken_reply.py", "reception_public.py", "reception_memory.py", "desk_dialogue.py", "dialogue_state.py", "dialogue_tools.py", "knowledge.py", "retention.py", "conversation.py", "natural.py", "triage.py", "hospital_desk.py", "doctor_choice.py", "department_guide.py", "resume.py", "schema.sql", "tracing.py", "hospital_link.py"),
    "hospital": ("app.py",),
    "voice": ("worker.py", "media_trace.py", "hinglish.py", "outcome.py", "acoustics.py", "local_speech.py", "decode_ahead.py", "free_speech.py",
              "overlap_audio.py", "sarvam_rest.py", "providers.py", "phone.py"),
}
API_FLAGS = ("VOCURA_CONVERSATION_ENGINE", "VOCURA_MODEL", "VOCURA_DIALOGUE_MODEL", "MAX_ACTIVE_CALLS", "MODEL_CONCURRENCY", "MODEL_WAIT_SECONDS", "MODEL_TURN_SECONDS",
             "MODEL_TIMEOUT_SECONDS")
FLAGS = ("VOCURA_LOCAL_HINGLISH", "VOCURA_STARTUP_PROBE", "OMP_NUM_THREADS", "OMP_WAIT_POLICY", "OPENBLAS_NUM_THREADS", "STT_PROVIDER", "VOCURA_HYBRID_AUTO_EN", "LOCAL_HINDI_MODEL",
         "VOCURA_AUDIO_CHECKS", "VOCURA_FREE_STT_SECONDS", "VOCURA_VOICE_IDLE", "VOCURA_HI_EXPANSION")


# Packages added by 2.0+S. Absent folders add nothing, so older checkouts still pass.
for service, package in (("api", "reception"), ("voice", "engine")):
    FILES[service] += tuple(p.relative_to(ROOT / "services" / service).as_posix()
                            for p in sorted((ROOT / "services" / service / package).glob("**/*.py")))
STACK = []


def compose(*args):
    return subprocess.check_output(["docker", "compose", *STACK, *args], cwd=ROOT, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-file", required=True)
    parser.add_argument("-f", "--file", action="append", required=True)
    args = parser.parse_args()
    STACK.extend(["-p", args.project, "--env-file", args.env_file])
    for name in args.file:
        STACK.extend(["-f", name])
    failed = False
    for service, files in FILES.items():
        # Compare bytes exactly, including line endings in the build context.
        hashes = json.loads(compose("exec", "-T", service, "python", "-B", "-c",
            "import hashlib,json,pathlib,sys; print(json.dumps({p.as_posix():hashlib.sha256(p.read_bytes()).hexdigest() "
            "for p in map(pathlib.Path,sys.argv[1:]) if p.is_file()}))", *files))
        changed = [name for name in files if hashes.get(name) != hashlib.sha256(
            (ROOT / "services" / service / name).read_bytes()).hexdigest()]
        print(service, "mismatched files", changed)
        failed |= bool(changed)
    services = json.loads(compose("config", "--format", "json"))["services"]
    for service, flags in (("api", API_FLAGS), ("voice", FLAGS)):
        expected = services[service]["environment"]
        actual = json.loads(compose("exec", "-T", service, "python", "-B", "-c",
            "import os,json,sys; print(json.dumps([os.getenv(k) for k in sys.argv[1:]]))", *flags))
        for name, value in zip(flags, actual, strict=True):
            matches = expected.get(name) == value
            print(name, value, "OK" if matches else "MISMATCH")
            failed |= not matches
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
