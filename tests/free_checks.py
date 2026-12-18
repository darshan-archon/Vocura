"""Run free integration cases on a disposable stack. No cloud speech or carrier.
From the repository root, run python tests/free_checks.py [--case V-01 ...].
See docs/OFFLINE_CHECKS.md for the separate API suite and model prerequisites.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "vocura-free18"
COMPOSE = ["docker", "compose", "--env-file", ".env", "-p", PROJECT, "-f", "tests/browser/recovery.compose.yaml",
           "-f", "tests/browser/offline.compose.yaml"]
ENV = {**os.environ, "VOCURA_TEST_SECRET": secrets.token_hex(32),
       "VOCURA_ISOLATED_URL": "http://127.0.0.1:15173"}
API = ["docker", "exec", "-e", "DEV_NO_PASSWORD=0", "-e", "MODEL_KEEP_ALIVE=2m",
       PROJECT+"-api-1", "python", "-u"]
VOICE = ["docker", "exec", PROJECT+"-voice-1", "python", "-u"]
EXTERNAL = {"SP-02": "Sarvam Bulbul and Saaras require provider access",
            "P-02": "real phone number, signed public webhook and handset",
            "X-01": "two physical devices on a shared media network"}
WEB = {
    "R-01": ["node", "tests/browser/check_registry.mjs"],
    "D-09": ["node", "tests/browser/reconnect.mjs"],
    "H-02": ["node", "tests/browser/recovery.mjs"],
    "H-04": ["node", "tests/browser/takeover-binding.mjs"],
    "paired-media": ["node", "tests/browser/paired-media.mjs"],
}
SPEECH = {
    "level-check": VOICE+["check_acoustics.py","--speech","/browser/ask.wav"],
    "SP-03": VOICE+["check_local_speech.py"],
    "SP-01": VOICE+["check_local_room.py"],
    "P-01": VOICE+["check_phone.py", "/browser/handoff.wav"],
    "V-01": ["node", "tests/browser/voice-local.mjs"],
    "V-02": ["node", "tests/browser/voice-local.mjs", "hindi"],
    "V-03": ["node", "tests/browser/voice-local.mjs", "mixed"],
    "spoken-hindi": VOICE+["check_hindi_routes.py"],
}
CASES = ["B-01", "speech-safety", *WEB, *SPEECH]


def command(args, **env):
    subprocess.run(args, cwd=ROOT, env={**ENV, **env}, check=True, timeout=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=CASES, help="Repeat to select several checks")
    parser.add_argument("--sound", type=Path, help="Also play a local repeated-sound test WAV, never patient audio")
    parser.add_argument("--reuse-images", action="store_true",
                        help="Use existing free test images and the local vocura-voice image without registry access")
    args = parser.parse_args()
    # API and voice code is bind-mounted in this project. Rebuild for changed
    # dependencies and rebuild the test web image after browser app changes.
    ENV["VOCURA_OFFLINE_VOICE_IMAGE"] = "vocura-voice" if args.reuse_images else PROJECT + "-voice"
    build = ["--no-build", "--pull", "never"] if args.reuse_images else ["--build"]
    wanted = set(args.case or CASES)
    filename = "free-checks-partial.json" if args.case else "free-checks.json"
    report = ROOT / ".runtime" / filename
    report.parent.mkdir(exist_ok=True)
    results = {key: {"outcome":"NOT RUN","reason":value} for key,value in EXTERNAL.items()}
    results.update({key:{"outcome":"NOT RUN"} for key in CASES if key in wanted})
    if args.sound:
        if not args.sound.is_file() or args.sound.suffix.lower() != ".wav":
            parser.error("Supply an existing synthetic or public WAV")
        results["audio-check"] = {"outcome":"NOT RUN"}

    def save():
        body = {"run_utc":start, "partial":bool(args.case), "cases":results}
        report.write_text(json.dumps(body,indent=2)+"\n",encoding="utf-8")

    def run(case, *commands):
        try:
            for cmd in commands:
                command(cmd, CHECK_TIMEOUT="1" if case == "H-02" else "0")
        except (subprocess.SubprocessError, OSError) as err:
            results[case] = {"outcome":"FAIL","error":type(err).__name__}
        else:
            results[case] = {"outcome":"PASS"}
        print(case, results[case]["outcome"], flush=True)
        save()

    start = datetime.now(timezone.utc).isoformat()
    existing = subprocess.check_output(["docker", "ps", "-aq", "--filter",
        "label=com.docker.compose.project="+PROJECT], cwd=ROOT, env=ENV)
    if existing.strip():
        parser.error("An isolated test project already exists. Finish that run before starting another.")
    save()
    try:
        command(COMPOSE+["up",*build,"-d","--wait","--wait-timeout","140","web"])
        time.sleep(3)
        if "B-01" in wanted:
            run("B-01",API+["check_bilingual.py"],API+["check_booking.py"])
        if "speech-safety" in wanted:
            run("speech-safety", API+["check_speech_safety.py"])
        for case, cmd in WEB.items():
            if case in wanted:
                run(case, cmd)
        if wanted.intersection(SPEECH) or args.sound:
            command(COMPOSE+["up",*build,"-d","--no-deps","--wait","--wait-timeout","120","voice"])
            for case, cmd in SPEECH.items():
                if case in wanted:
                    run(case, cmd)
            if args.sound:
                run("audio-check", ["docker","cp",str(args.sound.resolve()),PROJECT+"-voice-1:/tmp/sound.wav"],
                    VOICE+["check_local_room.py","--sound","/tmp/sound.wav"])
    finally:
        command(COMPOSE+["down"])
    print(report)
    return int(any(value["outcome"]!="PASS" for key,value in results.items() if key not in EXTERNAL))


if __name__ == "__main__":
    raise SystemExit(main())
