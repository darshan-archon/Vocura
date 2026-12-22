#!/usr/bin/env bash
# VOCURA 2.0+S isolated test stack. Run inside the VocuraLocal WSL instance as root:
#   bash tests/v2s/v2s.sh init|build|start|stop|status|login|logs <svc>|test <suite>|egress|release|manifest|destroy
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PROJECT=vocura-v2s
ENV_FILE=/root/vocura-v2s.env
DEMO_ROOT=/mnt/g/Vocura-local/Vocura
SPEECH_DIR="$DEMO_ROOT/.runtime/speech-models"
MODEL=qwen3.5:4b
OUT="$ROOT/.runtime/v2s"   # ignored by git

dc() {
  docker compose -p "$PROJECT" --project-directory "$ROOT" --env-file "$ENV_FILE" \
    -f "$ROOT/compose.yaml" -f "$ROOT/tests/v2s/compose.v2s.yaml" "$@"
}

guard() {
  [[ "$ROOT" != "$DEMO_ROOT" ]] || { echo "Refusing: this is the demo checkout, not the 2.0+S worktree."; exit 1; }
  [[ -f "$ENV_FILE" ]] || { echo "Missing $ENV_FILE. Run: bash tests/v2s/v2s.sh init"; exit 1; }
  local key
  for key in $(compgen -e | grep -E '^(V2S_|VOCURA_|SARVAM_|STT_PROVIDER|OLLAMA_URL|HOSPITAL_|COMPOSE_)' || true); do
    unset "$key"   # shell variables would silently win over the lab env file
  done
  dc config --format json | python3 -B "$ROOT/tests/v2s/guard.py"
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

test_api()      { suite api-default-limits dc exec -T api python -B -m unittest discover; }
test_api_raised() { suite api-raised-limits dc exec -T -e MAX_ACTIVE_CALLS=500 -e MAX_CALLS_PER_MINUTE=500 api python -B -m unittest discover; }
test_hospital() { suite hospital dc exec -T hospital python -B -m unittest discover; }
test_voice() {
  # The image holds no test files, so the source is mounted here only. `release` separately checks the image.
  suite voice docker run --rm --network none -v "$ROOT/services/voice:/app:ro" -v "$SPEECH_DIR:/models:ro" \
    -e SPEECH_MODELS=/models -e SERVICE_TOKEN=test -e LIVEKIT_API_KEY=test \
    -e LIVEKIT_API_SECRET=testtesttesttesttesttesttesttest -e LIVEKIT_URL=ws://127.0.0.1:7880 \
    "$PROJECT-voice" python -B -m unittest discover
}
test_lab() { suite lab python3 -B -m unittest discover -s "$ROOT/tests/v2s"; }

case "${1:-}" in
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
LOCAL_HINDI_MODEL=small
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
  build)  guard; dc build ;;
  start)
    guard
    dc up -d --wait --wait-timeout 300
    dc exec -T ollama ollama show "$MODEL" >/dev/null 2>&1 \
      || { echo "$MODEL is not in the shared model volume; the lab never downloads models."; exit 1; }
    echo "Patient http://localhost:6173/   Staff http://localhost:6173/staff   Hospital http://localhost:9100/" ;;
  stop)   guard; dc stop ;;
  status) guard; dc ps -a; dc exec -T ollama ollama list || true ;;
  login)  guard; grep -E '^(RECEPTION|SUPERVISOR)_(LOGIN|PASSWORD)=' "$ENV_FILE" ;;
  logs)   guard; dc logs --tail 80 "${2:?service name}" ;;
  test)
    guard; demo_stopped
    failed=0
    case "${2:-all}" in
      all) for one in lab api api_raised hospital voice; do "test_$one" || failed=1; done ;;
      lab|api|api_raised|hospital|voice) "test_$2" || failed=1 ;;
      *) echo "suites: all lab api api_raised hospital voice"; exit 2 ;;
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
  egress)   # every service must fail to reach outside addresses, by number and by name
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
  *) echo "usage: $0 init|build|start|stop|status|login|logs <svc>|test [suite]|replay <file>|audio <file>|egress|release|manifest|destroy"; exit 2 ;;
esac
