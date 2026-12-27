#!/usr/bin/env bash
# VOCURA 2.0+S isolated test stack. Run inside the VocuraLocal WSL instance as root:
#   bash tests/v2s/v2s.sh init|build|start|stop|status|login|logs <svc>|test <suite>|bench|egress|release|manifest|destroy
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PROJECT=vocura-v2s
ENV_FILE=/root/vocura-v2s.env
DEMO_ROOT=/mnt/g/Vocura-local/Vocura
SPEECH_DIR="$DEMO_ROOT/.runtime/speech-models"
[[ -d "$SPEECH_DIR" ]] || SPEECH_DIR="$ROOT/.runtime/speech-models"   # a laptop without the demo checkout
MODEL=qwen3.5:4b
OUT="$ROOT/.runtime/v2s"   # ignored by git
overlay=()
checks=()

dc() {
  docker compose -p "$PROJECT" --project-directory "$ROOT" --env-file "$ENV_FILE" \
    -f "$ROOT/compose.yaml" -f "$ROOT/tests/v2s/compose.v2s.yaml" "${overlay[@]}" "$@"
}

guard() {
  [[ "$ROOT" != "$DEMO_ROOT" ]] || { echo "Refusing: this is the demo checkout, not the 2.0+S worktree."; exit 1; }
  [[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE. Run: bash tests/v2s/v2s.sh init"; exit 1; }
  local key
  for key in $(compgen -e | grep -E '^(V2S_|VOCURA_|SARVAM_|STT_PROVIDER|OLLAMA_URL|HOSPITAL_|COMPOSE_)' || true); do
    unset "$key"   # shell variables would silently win over the lab env file
  done
  dc config --format json | python3 -B "$ROOT/tests/v2s/guard.py" "${checks[@]}"
}

# Refuse to reconfigure on unknown call state. Operator also reserves the lab on the board.
idle_lab() {
  exec 8>/tmp/v2s-full.lock
  flock -n 8 || { echo "Lab busy"; exit 1; }
  dc exec -T api python -B - <<'PY'
import psycopg
with psycopg.connect() as db:
    if db.execute("SELECT EXISTS (SELECT 1 FROM calls WHERE closed_at IS NULL)").fetchone()[0]:
        raise SystemExit("Open call. End the call before switching.")
PY
}

hosted_overlay() {
  overlay=(-f "$ROOT/tests/v2s/compose.hosted.yaml")
  checks=(--hosted)
}

demo_stopped() {
  [[ -z "$(docker ps -q --filter label=com.docker.compose.project=vocura)" ]] \
    || { echo "The demo is running and shares this GPU and CPU. Stop it before running tests."; exit 1; }
}

rand() { openssl rand -hex "${1:-24}"; }

# suite <name> <command...>: keep the whole log, print the summary, fail on zero tests or a nonzero exit.
suite() {
  local name="$1" log="$OUT/$1.log" code=0; shift
  mkdir -p "$OUT"
  "$@" >"$log" 2>&1 || code=$?
  local ran; ran="$(grep -oE '^Ran [0-9]+ tests? in .*' "$log" | tail -1 || true)"
  if [[ -z "$ran" || "$ran" == "Ran 0 tests"* ]]; then echo "$name: NO TESTS DISCOVERED (exit $code)"; return 1; fi
  echo "$name: $ran | $(grep -E '^(OK|FAILED)' "$log" | tail -1) | exit $code"
  return "$code"
}

# These look at locks or connections of the whole database server, so nothing may run beside them.
ALONE="test_audit test_booking_outcomes test_day_wait test_model_pipeline"

# api_suite <name> [exec options]: every API test file in four balanced shards, each test class in its own schema.
api_suite() {
  local name="$1" failed=0 total=0 expected part n; shift
  local logs="$OUT/$name" shards pids=()
  rm -rf "$logs"; mkdir -p "$logs"
  mapfile -t shards < <(ALONE="$ALONE" python3 -B - "$ROOT/services/api" <<'PY'
import os, pathlib, re, sys
size = {f.stem: len(re.findall(r"^    (?:async )?def test_", f.read_text(encoding="utf-8"), re.M))
        for f in pathlib.Path(sys.argv[1]).glob("test_*.py") if f.stem not in os.environ["ALONE"].split()}
shards = [[0, []] for _ in range(4)]
for name in sorted(size, key=lambda n: (-size[n], n)):  # largest first, onto the lightest shard
    least = min(shards, key=lambda s: s[0])
    least[0] += size[name]; least[1].append(name)
print("\n".join(" ".join(names) for _, names in shards))
PY
)
  for part in 0 1 2 3; do
    suite "$name/$part" dc exec -T "$@" api python -B -m unittest ${shards[$part]} </dev/null & pids+=($!)
  done
  for part in "${pids[@]}"; do wait "$part" || failed=1; done
  suite "$name/alone" dc exec -T "$@" api python -B -m unittest $ALONE </dev/null || failed=1
  expected="$(dc exec -T api python -B -c 'import unittest; print(unittest.defaultTestLoader.discover(".").countTestCases())' </dev/null 2>/dev/null | tail -1)"
  for part in "$logs"/*.log; do
    n="$(grep -oE '^Ran [0-9]+' "$part" | tail -1 | tr -dc 0-9 || true)"; total=$((total + ${n:-0}))
  done
  [[ "$total" == "$expected" ]] || failed=1
  echo "$name: $total of $expected discovered tests ran | $([[ $failed == 0 ]] && echo OK || echo FAILED)"
  return "$failed"
}

test_api()        { api_suite api-default-limits; }
test_api_raised() { api_suite api-raised-limits -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=500; }
test_hospital() { suite hospital dc exec -T hospital python -B -m unittest discover; }
test_voice() {
  # The image holds no test files, so the source is mounted here only. `release` separately checks the image.
  suite voice docker run --rm --network none -v "$ROOT/services/voice:/app:ro" -v "$SPEECH_DIR:/models:ro" \
    -e SPEECH_MODELS=/models -e SERVICE_TOKEN=test -e LIVEKIT_API_KEY=test \
    -e LIVEKIT_API_SECRET=testtesttesttesttesttesttesttest -e LIVEKIT_URL=ws://127.0.0.1:7880 \
    "$PROJECT-voice" python -B -m unittest discover
}
test_bench() {   # the 30 development conversations with recorded model answers. Fails if one gets worse.
  mkdir -p "$OUT"
  dc exec -T -e PYTHONPATH=/app:/bench api python -B -W ignore /bench/run.py </dev/null >"$OUT/bench-replay.log" 2>&1 \
    && echo "bench: $(tail -1 "$OUT/bench-replay.log") | OK" || { echo "bench: FAILED"; tail -15 "$OUT/bench-replay.log"; return 1; }
}
test_event() {   # the same conversations on the new engine, without and with its natural replies.
  mkdir -p "$OUT"; local pids=() failed=0 one
  for one in "" --natural; do
    ( dc exec -T -e PYTHONPATH=/app:/bench api python -B -W ignore /bench/run.py --engine event $one </dev/null >"$OUT/bench-event$one.log" 2>&1 \
      && echo "event$one: $(tail -1 "$OUT/bench-event$one.log") | OK" || { echo "event$one: FAILED"; tail -15 "$OUT/bench-event$one.log"; exit 1; } ) & pids+=($!)
  done
  for one in "${pids[@]}"; do wait "$one" || failed=1; done; return "$failed"
}
test_shadow() {   # the same conversations with the new engine watching. Fails if a reply changes or nothing is compared.
  mkdir -p "$OUT"
  dc exec -T -e PYTHONPATH=/app:/bench api python -B -W ignore /bench/run.py --engine shadow </dev/null >"$OUT/bench-shadow.log" 2>&1 \
    && { grep "^shadow" "$OUT/bench-shadow.log"; echo "shadow: OK"; } || { echo "shadow: FAILED"; tail -15 "$OUT/bench-shadow.log"; return 1; }
}
test_lab() { suite lab python3 -B -m unittest discover -s "$ROOT/tests/v2s"; }

case "${1:-}" in
  phone-on|phone-off)
    guard
    idle_lab
    overlay=(-f "$ROOT/compose.phone.yaml" -f "$ROOT/compose.phone-lab.yaml")
    checks=(--phone)
    guard
    if [[ $1 == phone-on ]]; then
      # Use a previously built lab image. Never start dependencies or a tunnel.
      dc up -d --no-deps --no-build --pull never --wait exotel-inbound
    else
      dc stop exotel-inbound
    fi ;;
  hosted-on|hosted-off)
    guard
    idle_lab
    if [[ $1 == hosted-on ]]; then
      [[ $(stat -c '%u:%a' /root/vocura-v2s-hosted.env) == 0:600 ]] || exit 1
      hosted_overlay
      guard
      # The guard clears V2S_ settings, so this one is given here. FEWER=0 is the old emergency rule, as in engines.sh.
      V2S_FEWER_FALSE_ALARMS=${FEWER:-1} dc up -d --no-deps --no-build --pull never --wait groq-relay api
    else
      # Restore the local event configuration even if the key file is missing.
      V2S_ENGINE=event V2S_NATURAL_REPLIES=1 V2S_FEWER_FALSE_ALARMS=${FEWER:-1} dc up -d --no-deps --no-build --pull never --wait api
      hosted_overlay
      dc stop groq-relay
    fi ;;
  init)
    if [[ -f "$ENV_FILE" ]]; then echo "$ENV_FILE already exists; leaving it."; exit 0; fi
    umask 077
    secret="isolated-$(rand)"
    # recovery / trial1 / isolated- are the markers the replay scripts require of a disposable stack.
    cat > "$ENV_FILE" <<ENV
# Synthetic credentials for the disposable 2.0+S test stack. Not used by the demo.
VOCURA_ENV=development
VOCURA_MEDIA_IP=127.0.0.1
STT_PROVIDER=local
LOCAL_HINDI_MODEL=indic
OLLAMA_URL=http://host.docker.internal:11434
SPEECH_MODELS_DIR=$SPEECH_DIR
RECEPTION_LOGIN=trial1
RECEPTION_PASSWORD=$(rand 12)
SUPERVISOR_LOGIN=trial2
SUPERVISOR_PASSWORD=$(rand 12)
SERVICE_TOKEN=$(rand)
POSTGRES_PASSWORD=$(rand)
VOCURA_DB_PASSWORD=$secret
HOSPITAL_DB_PASSWORD=isolated-$(rand)
LIVEKIT_API_KEY=recovery
LIVEKIT_API_SECRET=$(rand 32)
ENV
    echo "Created $ENV_FILE (synthetic values, root-only)." ;;
  build)  guard; shift; dc build "$@" ;;   # after a crash mid-build: build --no-cache api
  start)
    guard
    dc up -d --wait --wait-timeout 300
    dc exec -T ollama ollama show "$MODEL" >/dev/null 2>&1 \
      || { echo "$MODEL is not in the shared model volume; the lab never downloads models."; exit 1; }
    # If the demo holds the card while Ollama starts, the model runs on the CPU and every screening times out.
    dc exec -T api python -c 'import model_gate; model_gate.warm()' </dev/null || true
    if dc exec -T ollama ollama ps </dev/null | grep -q '100% CPU'; then
      echo "WARNING: $MODEL is not on the graphics card. Stop the demo, then: docker restart $PROJECT-ollama-1"
    fi
    echo "Patient http://localhost:6173/   Staff http://localhost:6173/staff   Hospital http://localhost:9100/" ;;
  stop)   guard; dc stop ;;
  status) guard; dc ps -a; dc exec -T ollama ollama list || true ;;
  login)  guard; grep -E '^(RECEPTION|SUPERVISOR)_(LOGIN|PASSWORD)=' "$ENV_FILE" ;;
  logs)   guard; dc logs --tail 80 "${2:?service name}" ;;
  test)
    guard; demo_stopped
    failed=0
    case "${2:-all}" in
      all)
        # The small suites share no state with each other. The API runs follow, one at a time.
        pids=(); for one in lab hospital voice bench shadow event; do "test_$one" & pids+=($!); done
        for one in "${pids[@]}"; do wait "$one" || failed=1; done
        for one in api api_raised; do "test_$one" || failed=1; done ;;
      lab|api|api_raised|hospital|voice|bench|shadow|event) "test_$2" || failed=1 ;;
      *) echo "suites: all lab api api_raised hospital voice bench shadow event"; exit 2 ;;
    esac
    echo "Logs: $OUT"; exit "$failed" ;;
  replay)   # replay <file under tests/> [args]: transcripts through the real API and local model
    guard; demo_stopped
    file="$ROOT/tests/$(basename "${2:?script name}")"; shift 2
    dc exec -T -e HOSPITAL_API_URL=http://hospital:8100 api python -B -u - "$@" < "$file" ;;
  audio)    # audio <file under tests/browser/> [args]: synthetic speech through LiveKit
    guard; demo_stopped
    file="/browser/$(basename "${2:?script name}")"; shift 2
    dc exec -T -e PYTHONPATH=/app:/tests voice python -B -u "$file" "$@" ;;
  bench)    # bench [--mode replay|record|real] [--only ID...] [--show]: see tests/benchmarks/README.md
    guard; demo_stopped; shift; failed=0
    if [[ " $* " == *" --final "* ]]; then
      echo "$(date -u +%FT%TZ) $(git -c safe.directory='*' -C "$ROOT" rev-parse --short HEAD) $*" >> "$ROOT/docs/v2s/evidence/locked-runs.log"
    fi
    dc exec -T api rm -rf /tmp/bench </dev/null
    dc exec -T -e PYTHONPATH=/app:/bench api python -B -W ignore /bench/run.py "$@" </dev/null || failed=1
    rm -rf "$OUT/bench-new"; dc cp api:/tmp/bench "$OUT/bench-new" >/dev/null 2>&1 || exit 1
    mkdir -p "$OUT/bench"; cp "$OUT"/bench-new/{dev,locked}-*.json "$OUT/bench/" 2>/dev/null || true
    if [[ -f "$OUT/bench-new/cassette.json" ]]; then cp "$OUT"/bench-new/{cassette,baseline}.json "$ROOT/tests/benchmarks/"; fi
    rm -rf "$OUT/bench-new"; echo "Results: $OUT/bench"; exit "$failed" ;;
  egress|hosted-egress)
    if [[ $1 == hosted-egress ]]; then hosted_overlay; fi
    guard; failed=0
    for svc in api hospital voice; do
      if dc exec -T "$svc" python -B - <<'PY'
import socket
for address in (("1.1.1.1", 443), ("8.8.8.8", 53), ("api.sarvam.ai", 443)):
    try:
        socket.create_connection(address, 3).close()
    except OSError:
        continue
    raise SystemExit("reached " + address[0])
PY
      then echo "$svc: no outside access"; else echo "$svc: OUTSIDE ACCESS OR CHECK FAILED"; failed=1; fi
    done
    for svc in web ollama livekit db; do
      # No Python here. Judge by network membership: internal, or the edge network without masquerading.
      nets="$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$(dc ps -q "$svc")")"
      for net in $nets; do
        rule="$(docker network inspect -f '{{.Internal}}|{{index .Options "com.docker.network.bridge.enable_ip_masquerade"}}' "$net")"
        [[ "$rule" == true* || "$rule" == *"|false" ]] || { echo "$svc: $net can route out"; failed=1; }
      done
      echo "$svc: on ${nets% } (checked by network rules)"
    done
    if [[ $1 == hosted-egress ]]; then
      # No model request. Prove rejection and end-to-end certificate verification.
      dc exec -T api python -B - <<'PY'
import socket, ssl
for host, code in [("example.invalid", b"403"), ("api.groq.com", b"200")]:
    with socket.create_connection(("groq-relay", 8080), 4) as sock:
        sock.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
        with sock.makefile("rb") as stream:
            reply = stream.readline()
            if stream.readline() != b"\r\n":
                raise SystemExit("Unexpected CONNECT headers")
        if reply.split()[1] != code:
            raise SystemExit("Relay policy failed")
        if code == b"200":
            with ssl.create_default_context().wrap_socket(sock, server_hostname=host):
                print("Relay target and certificate checked")
PY
    else
      [[ -z "$(docker ps -q --filter label=com.docker.compose.project=vocura-v2s --filter label=com.docker.compose.service=groq-relay)" ]] || failed=1
    fi
    exit "$failed" ;;
  release)
    guard
    python3 -B "$ROOT/tests/check_running_release.py" --project "$PROJECT" --env-file "$ENV_FILE" \
      -f compose.yaml -f tests/v2s/compose.v2s.yaml ;;
  manifest)
    guard; mkdir -p "$OUT"
    python3 -B "$ROOT/tests/v2s/manifest.py" "$PROJECT" > "$OUT/manifest.json"
    echo "$OUT/manifest.json" ;;
  destroy)
    guard
    # Never `down -v`. Remove only this project's own volumes by exact name.
    dc down --remove-orphans
    docker volume rm "${PROJECT}_records" "${PROJECT}_speech-budget" 2>/dev/null || true
    echo "Disposable v2s stack and its database removed." ;;
  *) echo "usage: $0 init|build|start|stop|status|login|logs <svc>|test [suite]|replay <file>|audio <file>|bench [options]|egress|release|manifest|destroy"; exit 2 ;;
esac
