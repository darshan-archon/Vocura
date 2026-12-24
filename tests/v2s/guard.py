"""Refuse any lab command whose merged Compose config could touch the demo or an outside service.

Reads `docker compose config --format json` on stdin. Prints names of problems, never values of secrets.
"""
import json
import sys

PROJECT = "vocura-v2s"
PORTS = {("livekit", "7890"), ("livekit", "7891"), ("livekit", "7892"), ("hospital", "9100"), ("web", "6173")}
VOLUMES = {"vocura-v2s_records", "vocura-v2s_speech-budget", "vocura_models"}
KEYS = ("SARVAM_API_KEY", "SARVAM_API_KEY_2", "SARVAM_API_KEY_3", "VOCURA_FREE_STT_KEY", "VOCURA_FREE_STT_KEY_2", "PAGER_URL",
        "REGISTRY_SMTP_HOST", "LAB_STATUS_URL", "BILLING_STATUS_URL")
FIXED = {"OLLAMA_URL": {"http://ollama:11434", "http://host.docker.internal:11434"},
         "HOSPITAL_SYSTEM_URL": {"http://hospital:8100", ""},
         "STT_PROVIDER": {"local"}, "VOCURA_FREE_STT_SECONDS": {"0"}, "V2S_REMOTE_SERVICES": {"none"},
         "V2S_MAX_REMOTE_COST_PER_CALL": {"0"}, "V2S_MAX_REMOTE_COST_PER_DAY": {"0"},
         "V2S_ENGINE": {"legacy", "shadow", "event"}, "V2S_LLM_PROVIDER": {"ollama"},
         "V2S_STT": {"local"}, "V2S_TTS": {"local"},
         # Without it a lab page falls back to port 7880, which is the demo.
         "PUBLIC_LIVEKIT_URL": {"ws://127.0.0.1:7890"}}


def problems(config):
    found = []
    if config.get("name") != PROJECT:
        found.append("project is not " + PROJECT)
    names = {v.get("name") for v in config.get("volumes", {}).values()}
    if not names <= VOLUMES:
        found.append("unexpected volume " + ", ".join(sorted(map(str, names - VOLUMES))))
    if config.get("networks", {}).get("default", {}).get("internal") is not True:
        found.append("default network is not internal")
    for name, service in config.get("services", {}).items():
        for port in service.get("ports", []):
            if port.get("host_ip") != "127.0.0.1" or (name, str(port.get("published"))) not in PORTS:
                found.append(f"{name} publishes an unexpected address")
        for mount in service.get("volumes", []):
            source = str(mount.get("source", ""))
            if (source == "shared-models" or "/Vocura/" in source) and not mount.get("read_only"):
                found.append(f"{name} mounts demo files writable")
            if mount.get("type") == "bind" and mount.get("target") == "/app":
                found.append(f"{name} mounts application source over the image")
        env = service.get("environment") or {}
        found += [f"{name}.{key} is set" for key in KEYS if env.get(key)]
        found += [f"{name}.{key} is not a lab value" for key, allowed in FIXED.items()
                  if key in env and str(env[key]) not in allowed]
    return found


if __name__ == "__main__":
    bad = problems(json.load(sys.stdin))
    for line in bad:
        print("REFUSED:", line, file=sys.stderr)
    raise SystemExit(bool(bad))
