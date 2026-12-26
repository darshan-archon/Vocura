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


def problems(config, *, hosted=False, phone=False):
    found = []
    if config.get("name") != PROJECT:
        found.append("project is not " + PROJECT)
    names = {v.get("name") for v in config.get("volumes", {}).values()}
    if hosted:
        names.discard("vocura-v2s_hosted-quota")
        if config.get("networks", {}).get("hosted", {}).get("internal") is not True:
            found.append("hosted network is not internal")
        if "groq-relay" not in config["services"]:
            found.append("missing relay")
    if not names <= VOLUMES:
        found.append("unexpected volume " + ", ".join(sorted(map(str, names - VOLUMES))))
    if config.get("networks", {}).get("default", {}).get("internal") is not True:
        found.append("default network is not internal")
    for name, service in config.get("services", {}).items():
        nets = set(service.get("networks") or {})
        if service.get("network_mode") not in (None, "service:livekit"):
            found.append(f"{name} invalid network mode")
        if name == "groq-relay":
            if (not hosted or nets != {"hosted", "outgoing"} or service.get("ports")
                    or service.get("entrypoint") != ["python", "-IB", "/relay.py", "--relay"]
                    or service.get("image") != "vocura-v2s-api"
                    or not service.get("read_only") or service.get("environment")):
                found.append("invalid relay")
        elif name == "api" and hosted:
            if nets != {"default", "hosted"} or service["environment"].get("VOCURA_ENV") != "development":
                found.append("invalid hosted API")
        elif nets - {"default", "edge"}:
            found.append(f"{name} invalid network")
        for port in service.get("ports", []):
            if (phone and name == "exotel-inbound" and port.get("host_ip") == "127.0.0.1"
                    and str(port.get("published")) == "18090" and str(port.get("target")) == "8090"):
                continue
            if port.get("host_ip") != "127.0.0.1" or (name, str(port.get("published"))) not in PORTS:
                found.append(f"{name} publishes an unexpected address")
        for mount in service.get("volumes", []):
            source = str(mount.get("source", ""))
            if "vocura-v2s-hosted" in source or mount.get("target") == "/run/secrets/v2s-hosted":
                if not (hosted and name == "api" and source == "/root/vocura-v2s-hosted.env"
                        and mount["target"] == "/run/secrets/v2s-hosted" and mount.get("read_only")):
                    found.append("unexpected hosted settings mount")
            if (source == "shared-models" or "/Vocura/" in source) and not mount.get("read_only"):
                found.append(f"{name} mounts demo files writable")
            if mount.get("type") == "bind" and mount.get("target") == "/app":
                found.append(f"{name} mounts application source over the image")
        env = service.get("environment") or {}
        if env.get("GROQ_API_KEY") or (env.get("V2S_HOSTED") == "1" and not (hosted and name == "api")):
            found.append("unexpected hosted settings")
        found += [f"{name}.{key} is set" for key in KEYS if env.get(key)]
        found += [f"{name}.{key} is not a lab value" for key, allowed in FIXED.items()
                  if key in env and str(env[key]) not in allowed]
    return found


def save_key():
    """Read directly from a terminal, never via arguments, pipes or shell history."""
    import getpass
    import os
    import re
    import tempfile
    import warnings

    if (os.getuid() != 0 or not sys.stdin.isatty()
            or os.environ.get("WSL_DISTRO_NAME") != "VocuraLocal"
            or not os.path.isfile("/root/vocura-v2s.env")):
        return 1
    warnings.simplefilter("error", getpass.GetPassWarning)
    key = getpass.getpass("Private input (hidden) > ")
    if not re.fullmatch(r"gsk_[A-Za-z0-9_-]{20,200}", key):
        return 1
    with tempfile.NamedTemporaryFile("w", dir="/root", delete=False) as tmp:
        try:
            os.fchmod(tmp.fileno(), 0o600)
            tmp.write("V2S_HOSTED=0\nV2S_HOSTED_SYNTHETIC=0\n"
                      "V2S_HOSTED_MODELS=openai/gpt-oss-120b,openai/gpt-oss-20b\n"
                      "V2S_HOSTED_LIMITS=10,100,8000,200000\n"
                      "GROQ_API_KEY=" + key + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            path = "/root/vocura-v2s-hosted.env"
            os.replace(tmp.name, path)
            with open(path, "r") as saved:
                info = os.fstat(saved.fileno())
                if (info.st_uid != 0 or info.st_mode & 0o777 != 0o600 or
                        saved.read().splitlines() != [
                            "V2S_HOSTED=0", "V2S_HOSTED_SYNTHETIC=0",
                            "V2S_HOSTED_MODELS=openai/gpt-oss-120b,openai/gpt-oss-20b",
                            "V2S_HOSTED_LIMITS=10,100,8000,200000", "GROQ_API_KEY=" + key]):
                    return 1
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
    print("saved")
    return 0


async def relay(reader, writer):
    import asyncio

    async def pump(src, dst):
        while data := await src.read(16384):
            dst.write(data)
            await dst.drain()

    upstream = None
    tasks = []
    try:
        async with asyncio.timeout(8):
            head = await reader.readuntil(b"\r\n\r\n")
            if head.split(b"\r\n", 1)[0] != b"CONNECT api.groq.com:443 HTTP/1.1":
                writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                await writer.drain()
                return
            # No caller-selected destination, no TLS termination, no request logs.
            remote, upstream = await asyncio.open_connection("api.groq.com", 443)
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            tasks = [asyncio.create_task(pump(reader, upstream)), asyncio.create_task(pump(remote, writer))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if upstream:
            upstream.close()
        writer.close()


async def serve():
    import asyncio
    async with await asyncio.start_server(relay, "0.0.0.0", 8080, limit=4096) as server:
        await server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1:] == ["--relay"]:
        import asyncio
        asyncio.run(serve())
        raise SystemExit
    if sys.argv[1:] == ["--save-key"]:
        try:
            result = save_key()
        except (Exception, KeyboardInterrupt):
            result = 1
        raise SystemExit(result)
    bad = problems(json.load(sys.stdin), hosted="--hosted" in sys.argv, phone="--phone" in sys.argv)
    for line in bad:
        print("REFUSED:", line, file=sys.stderr)
    raise SystemExit(bool(bad))
