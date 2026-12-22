"""Release manifest for the lab: revision, source hashes, images, models, flags and hardware. No secret values."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FLAGS = ("STT_PROVIDER", "LOCAL_HINDI_MODEL", "VOCURA_FREE_STT_SECONDS", "VOCURA_AUDIO_CHECKS", "VOCURA_OVERLAP_REVIEW",
         "VOCURA_LOCAL_HINGLISH", "VOCURA_HYBRID_AUTO_EN", "OLLAMA_URL", "MAX_ACTIVE_CALLS", "MODEL_CONCURRENCY",
         "MODEL_WAIT_SECONDS", "MODEL_TURN_SECONDS", "MODEL_TIMEOUT_SECONDS")


def run(*args):
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=60).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def wsl_path(text):
    text = text.strip().replace("\\", "/")
    return Path(f"/mnt/{text[0].lower()}{text[2:]}") if text[1:2] == ":" else Path(text)


def revision():
    """Read the worktree's HEAD directly: git inside WSL cannot follow the Windows path in .git."""
    git = ROOT / ".git"
    folder = wsl_path(git.read_text().split(":", 1)[1]) if git.is_file() else git
    head = (folder / "HEAD").read_text().strip()
    if not head.startswith("ref: "):
        return {"commit": head, "branch": None}
    ref = head[5:]
    common = folder / (folder / "commondir").read_text().strip() if (folder / "commondir").exists() else folder
    if (common / ref).exists():
        commit = (common / ref).read_text().strip()
    else:
        packed = (common / "packed-refs").read_text().splitlines()
        commit = next((line.split()[0] for line in packed if line.endswith(" " + ref)), None)
    return {"commit": commit, "branch": ref.removeprefix("refs/heads/")}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(folder):
    skip = {"node_modules", "dist", "__pycache__", ".runtime", "backups"}
    files = {}
    for base, dirs, names in os.walk(ROOT / folder):
        dirs[:] = sorted(set(dirs) - skip)
        for name in sorted(names):
            path = Path(base, name)
            files[path.relative_to(ROOT).as_posix()] = digest(path)
    return files


def main(project):
    images, flags = {}, {}
    for line in (run("docker", "ps", "-a", "--filter", "label=com.docker.compose.project=" + project,
                     "--format", "{{.Names}}") or "").splitlines():
        info = json.loads(run("docker", "inspect", line) or "[{}]")[0]
        service = info["Config"]["Labels"]["com.docker.compose.service"]
        images[service] = {"tag": info["Config"]["Image"], "id": info["Image"], "state": info["State"]["Status"]}
        env = dict(item.split("=", 1) for item in info["Config"]["Env"])
        shown = {k: v for k, v in env.items() if k in FLAGS or k.startswith("V2S_")}
        if service in ("api", "voice"):
            flags[service] = shown
    files = {k: v for folder in ("services", "apps/web", "contracts") if (ROOT / folder).exists()
             for k, v in tree(folder).items()}
    memory = next((line.split(":")[1].strip() for line in Path("/proc/meminfo").read_text().splitlines()
                   if line.startswith("MemTotal")), None)
    cpu = next((line.split(":")[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), None)
    print(json.dumps({
        "created": datetime.now(timezone.utc).isoformat(), "project": project, **revision(),
        "source_digest": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        "images": images, "flags": flags,
        "models": run("docker", "exec", project + "-ollama-1", "ollama", "list"),
        "speech_models": {p.relative_to("/mnt/g/Vocura-local/Vocura/.runtime/speech-models").as_posix(): p.stat().st_size
                          for p in sorted(Path("/mnt/g/Vocura-local/Vocura/.runtime/speech-models").rglob("*")) if p.is_file()},
        "audio_fixtures": {p.name: digest(p) for p in sorted((ROOT / "tests/browser").glob("*.wav"))},
        "hardware": {"cpu": cpu, "threads": os.cpu_count(), "memory": memory, "kernel": platform.release(),
                     "gpu": run("/usr/lib/wsl/lib/nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader")},
        "files": files}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
